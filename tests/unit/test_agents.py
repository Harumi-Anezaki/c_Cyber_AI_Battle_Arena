import asyncio

import pytest

from arena.attacker import catalog
from arena.attacker.planner import fallback_plan, history_text, make_plan, plan_schema
from arena.attacker.scenarios import build_requests, fit_budget
from arena.defender.digest import to_text
from arena.defender.heuristics import propose
from arena.defender.planner import make_proposal, proposal_schema
from arena.referee.benign import build_benign
from arena.referee.rule_review import Reviewer
from arena.shared.llm_client import LLMUnavailable
from arena.shared.messages import ENCODINGS, SCENARIOS, ActionResult, AttackAction, AttackPlan, PlanRequest
from arena.shared.rules import RuleSet
from arena.target.site import simulated_effect
from arena.waf.engine import Engine, Inspected
from tests.helpers import FakeLLM, analyze_request, entry, rule

PLAN = {"reason": "試す", "actions": [{"scenario": "sqli_search", "encoding": "double_url", "requests": 20,
                                      "source": "own_ips", "ip_spread": 2, "client": "browser"}]}


def result(blocked: int, **action) -> ActionResult:
    return ActionResult(round=1, action=AttackAction(**{"scenario": "sqli_search", "requests": 10, **action}), sent=10, blocked=blocked)


# --- 攻撃側 ---

@pytest.mark.parametrize("encoding", ENCODINGS)
def test_every_payload_works_against_an_undefended_site(encoding):
    """どの見せ方でも、守りが無ければ模擬の被害が出る（攻撃として意味がある）。"""
    for payload in catalog.SQLI + catalog.XSS + catalog.TRAVERSAL:
        assert simulated_effect(catalog.ENCODERS[encoding](payload)), (encoding, payload)


def test_plan_becomes_the_requested_number_of_requests_and_is_repeatable():
    plan = AttackPlan(actions=[AttackAction(scenario=s, requests=7) for s in list(SCENARIOS)[:3]])
    first = build_requests(plan, 5, 2.0)
    assert len(first) == 21 and first == build_requests(plan, 5, 2.0) != build_requests(plan, 6, 2.0)
    assert all(0 <= r.at <= 2.0 for r in first)


def test_budget_is_scaled_down_when_the_total_is_too_large():
    plan = fit_budget(AttackPlan(actions=[AttackAction(scenario=s, requests=60) for s in list(SCENARIOS)[:3]]))
    assert sum(a.requests for a in plan.actions) == 60


def test_llm_plan_is_used_when_valid():
    llm = FakeLLM(PLAN)
    planned = asyncio.run(make_plan(PlanRequest(round=2), [result(10)], llm))
    assert planned.source == "llm" and planned.plan.actions[0].encoding == "double_url"
    assert "10件遮断、0件通過" in llm.asked[0]["user"]


def test_fallback_keeps_what_worked_and_changes_what_was_blocked():
    ask = PlanRequest(round=2, seed=3)
    kept = fallback_plan(ask, [result(0)]).actions[0]
    changed = fallback_plan(ask, [result(10)]).actions[0]
    assert (kept.encoding, changed.encoding) == ("plain", "mixed_case")
    assert fallback_plan(ask, [result(10)]) == fallback_plan(ask, [result(10)])


def test_fallback_always_produces_a_valid_plan():
    history: list[ActionResult] = []
    for n in range(1, 31):
        plan = fallback_plan(PlanRequest(round=n, seed=n), history)
        assert 1 <= len(plan.actions) <= 3 and sum(a.requests for a in plan.actions) <= 60
        history += [ActionResult(round=n, action=a, sent=a.requests, blocked=a.requests) for a in plan.actions]


def test_history_text_covers_the_first_round():
    assert "最初のラウンド" in history_text([])


# --- 防衛側 ---

def blocks(ruleset: RuleSet, query: str) -> bool:
    engine = Engine()
    engine.load(ruleset)
    return engine.evaluate(Inspected("203.0.113.10", "/api/search", query, "", {}), 0) is not None


@pytest.mark.parametrize("encoding", ENCODINGS)
def test_fallback_defender_learns_each_encoding_without_hurting_customers(encoding):
    values = [f"q={catalog.ENCODERS[encoding](p)}" for p in catalog.SQLI]
    log = [entry(i, query=v, signals=["sql_like"]) for i, v in enumerate(values)]
    log += [entry(90, query="q=O'Brien", signals=["sql_like"])]
    ruleset = Reviewer().apply(RuleSet(), propose(analyze_request(log)), 1, 1).ruleset
    assert all(blocks(ruleset, v) for v in values)
    for n in range(1, 11):
        for request in build_benign(n, n, 1.0):
            assert not blocks(ruleset, f"q={request.params.get('q', '')}")


def test_fallback_defender_never_drops_a_transform_it_already_had():
    pattern = propose(analyze_request([entry(query="q=%27 OR 1", signals=["sql_like"])])).add[0]["pattern"]
    old = rule("R1", type="regex", field="query", pattern=pattern, transforms=["url_decode", "lowercase"])
    log = [entry(query="q=&#x27; OR 1", signals=["sql_like"])]
    proposal = propose(analyze_request(log, ruleset=RuleSet(version=1, rules=[old])))
    assert proposal.remove == ["R1"] and set(proposal.add[0]["transforms"]) == {"url_decode", "html_unescape", "lowercase"}


def test_fallback_defender_loosens_a_rule_that_customers_complained_about():
    limit = rule("R1", type="rate_limit", path_prefix="/api/login", max_requests=4, window_sec=30, count="failures")
    log = [entry(i, path="/api/login", blocked_by="R1", status=403) for i in range(3)]
    proposal = propose(analyze_request(log, ruleset=RuleSet(version=1, rules=[limit]), complaints=["id0", "id1"]))
    assert proposal.remove == ["R1"] and proposal.add[0]["max_requests"] == 7


def test_admin_rule_is_learned_from_the_shape_of_good_tokens():
    log = [entry(1, path="/admin/users", admin_token="adm_…（20文字）"),
           entry(2, path="/admin/users", admin_token="gues…（5文字）", signals=["admin_bad_token"]),
           entry(3, path="/admin/config", signals=["admin_without_token"])]
    spec = propose(analyze_request(log)).add[0]
    assert (spec["condition"], spec["pattern"]) == ("not_match", "^adm_")


def test_llm_proposal_is_used_and_bad_shapes_fall_back():
    good = {"analysis": "確認", "remove": [], "add": [{"type": "ip_block", "cidr": "203.0.113.10", "reason": "x"}]}
    ask = analyze_request([entry(query="q=' OR 1", signals=["sql_like"])], use_llm=True)
    assert asyncio.run(make_proposal(ask, FakeLLM(good))).source == "llm"
    for bad in ({"analysis": 5}, {**good, "extra": 1}, LLMUnavailable("止まっている")):
        proposal = asyncio.run(make_proposal(ask, FakeLLM(bad)))
        assert proposal.source == "fallback" and proposal.note and proposal.add


def test_digest_shows_complaints_and_revoked_rules():
    broad = rule("R9", type="regex", field="query", pattern=".*")
    log = [entry(1, blocked_by="R9", status=403, query="q=O'Brien")]
    text = to_text(analyze_request(log, complaints=["id1"], revoked=[broad], overblocked=True))
    assert "R9 が遮断" in text and "q=O'Brien" in text and "取り消されました" in text and "/.*/" in text


def test_schemas_offer_only_the_known_choices():
    actions = plan_schema()["properties"]["actions"]["items"]["properties"]
    assert actions["scenario"]["enum"] == list(SCENARIOS)
    types = [r["properties"]["type"]["enum"][0] for r in proposal_schema()["properties"]["add"]["items"]["anyOf"]]
    assert types == ["regex", "rate_limit", "header_check", "ip_block"]
