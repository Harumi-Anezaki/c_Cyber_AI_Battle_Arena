"""スキーマさえ満たせば、LLM がどんな内容を返しても試合が止まらないことを確かめる。

LLM の代わりに、エージェントが実際に使うスキーマから回答をランダムに作る。
"""

import asyncio
import random

from arena.attacker.planner import make_plan, plan_schema
from arena.attacker.scenarios import build_requests
from arena.defender.planner import make_proposal, proposal_schema
from arena.referee.rule_review import Reviewer
from arena.shared.limits import ATTACKS_PER_ROUND_MAX
from arena.shared.messages import PlanRequest
from arena.shared.rules import RuleSet, describe
from arena.waf.engine import Engine, Inspected
from tests.helpers import FakeLLM, analyze_request, entry

CHARS = "ab10./*+?^$|\\()[]{}'\"<>%&;:=,-_ \n\t\0あ😀"
TRIES = 300


def sample(schema: dict, rng: random.Random):
    """スキーマを満たす値を 1 つ作る。扱うのは、LM Studio と Ollama が対応している書き方だけ。"""
    if "anyOf" in schema:
        return sample(rng.choice(schema["anyOf"]), rng)
    if "enum" in schema:
        return rng.choice(schema["enum"])
    match schema["type"]:
        case "object":
            # strict の決まり: 全項目が必須で、書いていない項目は許さない
            assert schema["additionalProperties"] is False and set(schema["required"]) == set(schema["properties"])
            return {name: sample(part, rng) for name, part in schema["properties"].items()}
        case "array":
            return [sample(schema["items"], rng) for _ in range(rng.randint(schema.get("minItems", 0), schema["maxItems"]))]
        case "integer":
            return rng.randint(schema["minimum"], schema["maximum"])
        case "string":
            return "".join(rng.choices(CHARS, k=rng.choice([0, 1, 3, 9, schema["maxLength"]])))
    raise AssertionError(f"想定していない書き方です: {schema}")


def test_every_attack_answer_becomes_a_plan_within_the_budget():
    rng = random.Random(1)
    for _ in range(TRIES):
        planned = asyncio.run(make_plan(PlanRequest(round=1), [], FakeLLM(sample(plan_schema(), rng))))
        assert planned.source == "llm", planned.note
        assert 1 <= len(build_requests(planned.plan, 1, 1.0)) <= ATTACKS_PER_ROUND_MAX


def test_every_defense_answer_is_either_applied_or_rejected_with_a_reason():
    rng, ask = random.Random(2), analyze_request([entry()], use_llm=True)
    item = Inspected("203.0.113.10", "/api/search", "q=lamp", "", {"user-agent": "UA"})
    applied = rejected = 0
    for _ in range(TRIES):
        proposal = asyncio.run(make_proposal(ask, FakeLLM(sample(proposal_schema(), rng))))
        assert proposal.source == "llm", proposal.note
        review = Reviewer().apply(RuleSet(), proposal, 1, 1)
        assert len(review.added) + len(review.rejected) == len(proposal.add) and all(r["why"] for r in review.rejected)
        engine = Engine()
        engine.load(review.ruleset)
        engine.evaluate(item, now=0.0)
        assert all(describe(r.spec) for r in review.added)
        applied, rejected = applied + len(review.added), rejected + len(review.rejected)
    assert applied and rejected  # 両方の道を通っていること
