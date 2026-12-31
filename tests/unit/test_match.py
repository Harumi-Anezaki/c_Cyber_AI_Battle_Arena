import asyncio
import json

import pytest
from pydantic import ValidationError

from arena.referee.app import StartRequest
from arena.referee.events import EventLog
from arena.referee.integrity import compare, snapshot
from arena.referee.match import Match, MatchConfig
from arena.referee.rule_review import Reviewer
from arena.shared.rules import Proposal, RuleSet
from tests.helpers import FakeLinks

BLOCK_ALL = {"type": "regex", "field": "query", "pattern": ".*", "reason": "全部止める"}
GOOD_RULE = {"type": "regex", "field": "query", "pattern": "' OR", "reason": "SQL風"}


def by_first_rule(record, ruleset):
    """ルールがあれば全部遮断し、SQL 風だけのルールなら攻撃だけを遮断する WAF のまね。"""
    for rule in ruleset.rules:
        if rule.spec.pattern == ".*" or "' OR" in record.query:
            return rule.id
    return None


def play(tmp_path, links, rounds=3, stop_at=None, pause=0.0, **config):
    async def main():
        events = EventLog()
        match = Match(MatchConfig(rounds=rounds, seed=1, duration=0.2, pause=pause, **config), links, events, tmp_path)
        task = asyncio.create_task(match.run())
        while stop_at and not any(e["type"] == stop_at for e in events.after(0)):
            await asyncio.sleep(0)
        if stop_at:
            task.cancel()
        return match, await task, events.after(0)

    return asyncio.run(main())


def test_good_defense_scores_and_rules_apply_from_the_next_round(tmp_path):
    links = FakeLinks(by_first_rule, [Proposal(source="llm", add=[GOOD_RULE])])
    _, result, events = play(tmp_path, links)
    assert [r["score"] for r in result["rounds"]] == [0.0, 100.0, 100.0]
    assert result["rules"][0]["blocked_attack"] == 40 and result["rules"][0]["blocked_benign"] == 0
    assert len(links.asked) == 2  # 最後のラウンドの後は、分析しない
    assert [e["type"] for e in events][:1] + [events[-1]["type"]] == ["match_started", "match_finished"]


def test_block_everything_is_penalized_mid_round_and_rolled_back_to_the_last_good_rules(tmp_path):
    links = FakeLinks(by_first_rule, [Proposal(source="llm", add=[GOOD_RULE]), Proposal(source="llm", add=[BLOCK_ALL])])
    _, result, events = play(tmp_path, links, rounds=4)
    assert [r["score"] for r in result["rounds"]] == [0.0, 100.0, -100.0, 100.0]
    over = next(i for i, e in enumerate(events) if e["type"] == "overblock")
    finished = [i for i, e in enumerate(events) if e["type"] == "round_finished"][2]
    assert over < finished and events[over]["data"]["benign_blocked"] == 5
    assert events[over]["data"]["revoked"] == ["R2"]
    assert [r.id for r in links.installed[-1].rules] == ["R1"]  # 良かった版に戻っている
    after = [e["data"] for e in events[over + 1:finished] if e["type"] == "traffic" and e["data"]["sender"] == "benign"]
    assert after and not any(d["blocked_by"] for d in after)     # 戻した後は、正常な通信が通る
    assert {r["id"]: r["status"] for r in result["rules"]} == {"R1": "active", "R2": "revoked"}
    assert links.asked[2].revoked[0].id == "R2" and links.asked[2].overblocked


def test_defender_never_receives_the_truth_label(tmp_path):
    links = FakeLinks(by_first_rule, [Proposal(source="llm", add=[BLOCK_ALL])])
    play(tmp_path, links, rounds=3)
    for ask in links.asked:
        text = ask.model_dump_json()
        assert "sender" not in text and '"attack"' not in text and "benign" not in text
        assert len(ask.log) == 60


def test_stopping_still_writes_a_report(tmp_path):
    match, result, events = play(tmp_path, FakeLinks(lambda *_: None), rounds=10, stop_at="round_finished")
    assert result["status"] == "stopped" and events[-1]["data"]["status"] == "stopped"
    assert len(result["rounds"]) == 1 and len(result["attack_plans"]) == 2  # 途中の第2ラウンドは成績に入れない
    saved = json.loads((tmp_path / match.id / "report.json").read_text(encoding="utf-8"))
    assert saved["status"] == "stopped" and "途中で停止" in (tmp_path / match.id / "report.md").read_text(encoding="utf-8")


def test_a_pause_for_viewers_slows_the_show_but_never_changes_the_result(tmp_path):
    def outcome(pause):
        links = FakeLinks(by_first_rule, [Proposal(source="llm", add=[GOOD_RULE]), Proposal(source="llm", add=[BLOCK_ALL])])
        _, result, events = play(tmp_path, links, pause=pause)
        return result["rounds"], [e for e in events if e["type"] != "traffic"]

    (plain, events), (paced, paced_events) = outcome(0), outcome(0.05)
    assert paced == plain and [e["type"] for e in paced_events] == [e["type"] for e in events]
    for shown, after in zip(paced_events, paced_events[1:]):
        if shown["type"] in ("attack_planned", "round_finished", "defense_planned"):
            assert after["ts"] - shown["ts"] > 0.03  # 見せた物を、読めるだけの間がある


@pytest.mark.parametrize("model", [MatchConfig, StartRequest])
def test_the_pause_has_a_limit(model):
    assert model().pause == 0  # 画面を使わない試合（battle コマンド）は待たない
    for pause in (-0.1, 5.1):
        with pytest.raises(ValidationError):
            model(pause=pause)


@pytest.mark.parametrize(("config", "engine", "use_llm", "label"), [
    ({}, "local", False, "LM Studio"),  # 何も選ばなければ、PC の外へは何も送らない。見本の LM Studio は止まっている
    ({"engine": "claude"}, "claude", True, "Claude Code"),
    ({"engine": "claude", "use_llm": False}, "claude", False, ""),
])
def test_both_agents_are_told_which_engine_to_ask(tmp_path, config, engine, use_llm, label):
    links = FakeLinks(lambda *_: None)
    _, result, events = play(tmp_path, links, rounds=2, **config)
    asks = links.planned + links.asked
    assert len(asks) == 3 and {(ask.engine, ask.use_llm) for ask in asks} == {(engine, use_llm)}
    assert result["llm"]["label"] == events[0]["data"]["llm"]["label"] == label


def test_missing_waf_records_end_the_match_with_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr("arena.referee.match.MISSING_RECORDS_SEC", 0.1)
    links = FakeLinks(lambda *_: None)
    links.drop_records = 2
    _, result, _ = play(tmp_path, links, rounds=1)
    assert result["status"] == "error" and "2 件足りません" in result["error"]


@pytest.mark.parametrize(("draft", "why"), [
    ({"type": "regex", "field": "query", "pattern": "(?=x)"}, "RE2"),
    ({"type": "regex", "field": "query", "pattern": "a" * 201}, "200"),
    ({"type": "rate_limit", "path_prefix": "/api/login", "max_requests": 0, "window_sec": 5}, "max_requests"),
    ({"type": "ip_block", "cidr": "example.com"}, "cidr"),
    ({"type": "header_check", "header": "x-admin-token", "condition": "match"}, "pattern"),
    ({"type": "python", "code": "import os"}, "python"),
    ({"type": "regex", "field": "query", "pattern": "x", "command": "del"}, "command"),
    ({}, "discriminator"),
])
def test_malformed_drafts_are_rejected_with_a_reason(draft, why):
    review = Reviewer().apply(RuleSet(), Proposal(source="llm", add=[draft]), 1, 1)
    assert not review.changed and why in review.rejected[0]["why"]


def test_rule_numbers_are_never_reused_and_duplicates_are_refused():
    reviewer = Reviewer()
    first = reviewer.apply(RuleSet(), Proposal(source="llm", add=[GOOD_RULE]), 1, 1)
    again = reviewer.apply(first.ruleset, Proposal(source="llm", add=[{**GOOD_RULE, "reason": "別の理由"}]), 2, 2)
    assert "同じルール" in again.rejected[0]["why"]
    swapped = reviewer.apply(first.ruleset, Proposal(source="llm", remove=["R1", "R77"], add=[BLOCK_ALL]), 2, 2)
    assert [r.id for r in swapped.ruleset.rules] == ["R2"] and [r.id for r in swapped.removed] == ["R1"]


def test_every_viewer_receives_every_event_of_the_current_match():
    async def main():
        log = EventLog()
        seen: dict[str, list[int]] = {"a": [], "b": []}

        async def watch(name: str) -> None:
            async for chunk in log.stream():
                seen[name].append(int(chunk.split("\n")[0][4:]))
                await asyncio.sleep(0.001 if name == "a" else 0.003)

        log.emit("x")
        log.clear()  # 前の試合の分は、後から来た画面には送らない
        tasks = [asyncio.create_task(watch("a")), asyncio.create_task(watch("b"))]
        for _ in range(30):
            log.emit("x")
            await asyncio.sleep(0.001)
        await asyncio.sleep(0.2)
        for t in tasks:
            t.cancel()
        return seen

    seen = asyncio.run(main())
    assert seen["a"] == seen["b"] == list(range(2, 32))


def test_integrity_detects_an_edited_file(tmp_path):
    for name in ("waf", "target"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "app.py").write_text("x = 1")
    before = snapshot(tmp_path)
    assert compare(before, snapshot(tmp_path))["ok"]
    (tmp_path / "waf" / "app.py").write_text("x = 2")
    assert compare(before, snapshot(tmp_path)) == {"ok": False, "checked": ["target", "waf"], "changed": ["waf"]}
