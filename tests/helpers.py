"""テストで共通に使う部品。"""

import asyncio

from arena.shared.messages import ActionResult, AnalyzeRequest, PlanRequest, PlanResult
from arena.shared.rules import Proposal, Rule, RuleSet, RuleSpec
from arena.shared.traffic import LogEntry, TrafficRecord
from pydantic import TypeAdapter

_SPEC = TypeAdapter(RuleSpec)


def rule(rule_id: str, **spec) -> Rule:
    return Rule(id=rule_id, source="fallback", added_round=1, spec=_SPEC.validate_python(spec))


def entry(i: int = 0, **changes) -> LogEntry:
    base = dict(id=f"id{i}", at=0.0, client_ip="203.0.113.10", method="GET", path="/api/search", query="q=lamp", body="",
                user_agent="UA", admin_token="", has_session=False, status=200, blocked_by=None, signals=[])
    return LogEntry(**{**base, **changes})


def analyze_request(log: list[LogEntry], **changes) -> AnalyzeRequest:
    base = dict(round=1, rounds=3, log=log, ruleset=RuleSet(), detection_rate=0.0, false_positive_rate=0.0, use_llm=False)
    return AnalyzeRequest(**{**base, **changes})


class FakeLLM:
    """決めた回答（または例外）を返す LLM の代わり。"""

    def __init__(self, answer):
        self.answer, self.asked = answer, []

    async def ask(self, **kwargs) -> dict:
        self.asked.append(kwargs)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class FakeLinks:
    """審判の相手役。WAF の代わりに、decide(記録, 今のルール) で遮断するかを決める。"""

    def __init__(self, decide, proposals=(), attacks: int = 20):
        self.decide, self.proposals, self.attacks = decide, list(proposals), attacks
        self.installed: list[RuleSet] = []
        self.asked: list[AnalyzeRequest] = []
        self.planned: list[PlanRequest] = []
        self.records_made: list[TrafficRecord] = []
        self.round = 0
        self.drop_records = 0

    async def engines(self) -> dict:
        return {"local": {"ready": False, "label": "LM Studio", "model": "m", "detail": "テスト"},
                "claude": {"ready": True, "label": "Claude Code", "model": "sonnet", "detail": ""}}

    async def start_match(self) -> None:
        self.installed.append(RuleSet())

    async def start_round(self, round_no: int) -> None:
        self.round = round_no

    async def put_ruleset(self, ruleset: RuleSet) -> None:
        self.installed.append(ruleset)

    def _record(self, sender: str, **changes) -> None:
        seq = len(self.records_made) + 1
        record = TrafficRecord(**entry(seq, **changes).model_dump(), seq=seq, round=self.round, sender=sender)
        record.blocked_by = self.decide(record, self.installed[-1])
        self.records_made.append(record)

    async def plan(self, ask: PlanRequest) -> PlanResult:
        self.planned.append(ask)
        action = {"scenario": "sqli_search", "requests": self.attacks}
        return PlanResult(plan={"actions": [action], "reason": "テスト"}, source="fallback")

    async def execute(self, round_no: int, seed: int, duration: float) -> list[ActionResult]:
        for _ in range(self.attacks):
            await asyncio.sleep(0.001)
            self._record("attack", query="q=' OR 1=1 --", signals=["sql_like"])
        action = {"scenario": "sqli_search", "requests": self.attacks}
        return [ActionResult(round=round_no, action=action, sent=self.attacks, blocked=0)]

    async def send_benign(self, requests) -> int:
        for request in requests:
            await asyncio.sleep(0.001)
            self._record("benign", path=request.path, client_ip=request.client_ip)
        return len(requests)

    async def records(self, after: int, wait: float) -> list[TrafficRecord]:
        await asyncio.sleep(0.002)
        visible = self.records_made[:len(self.records_made) - self.drop_records]
        return [r for r in visible if r.seq > after]

    async def analyze(self, ask: AnalyzeRequest) -> Proposal:
        self.asked.append(ask)
        return self.proposals.pop(0) if self.proposals else Proposal(source="fallback")
