"""試合の進行。

正解ラベル・成績・採用したルールを持つのは、このプロセスだけ。
防衛側に渡すログからは、正解ラベルを取り除く。
"""

import asyncio
import time
from collections import Counter, defaultdict
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from arena.referee import report
from arena.referee.benign import build_benign
from arena.referee.events import EventLog
from arena.referee.integrity import compare, snapshot
from arena.referee.links import LinkError, Links
from arena.referee.rule_review import Review, Reviewer
from arena.referee.scoring import RoundScore, summarize
from arena.shared.limits import DEFAULT_ROUNDS, MATCH_TIMEOUT_SEC, clamp_rounds
from arena.shared.messages import AnalyzeRequest, Engine, PlanRequest
from arena.shared.rules import Rule, RuleSet, describe
from arena.shared.traffic import LogEntry, TrafficRecord

MISSING_RECORDS_SEC = 3.0


class MatchConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rounds: int = DEFAULT_ROUNDS
    seed: int = Field(default=0, ge=0, le=2**31 - 1)
    use_llm: bool = True
    engine: Engine = "local"
    duration: float = Field(default=4.0, ge=0.2, le=10.0)  # 1 ラウンドの通信を流す秒数
    pause: float = Field(default=0.0, ge=0.0, le=5.0)  # 作戦・判定・ルールを、見ている人が読むための間（秒）。採点には関わらない

    @field_validator("rounds")
    @classmethod
    def _within_limit(cls, value: int) -> int:
        return clamp_rounds(value)


def rule_view(rule: Rule) -> dict:
    """画面とレポートに出す形。"""
    return {
        "id": rule.id, "type": rule.spec.type, "text": describe(rule.spec), "reason": rule.spec.reason,
        "source": rule.source, "added_round": rule.added_round, "spec": rule.spec.model_dump(exclude={"reason"}),
    }


class Match:
    def __init__(self, config: MatchConfig, links: Links, events: EventLog, reports_dir: Path):
        self.config, self.links, self.events, self.reports_dir = config, links, events, reports_dir
        self.id = f"{time.strftime('%Y-%m-%d_%H%M%S')}_seed{config.seed}"
        self.started_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        self.llm: dict = {}
        self.scores: list[RoundScore] = []  # 終わったラウンドだけ
        self.plans: list[dict] = []
        self.ruleset = RuleSet()
        self.good = [RuleSet()]  # 過剰遮断を起こさなかった版。最後が最新
        self.rules_seen: dict[str, dict] = {}
        self.hits: dict[str, Counter] = defaultdict(Counter)
        self._reviewer = Reviewer()
        self._version = 0
        self._seq = 0

    async def run(self) -> dict:
        """最後まで進め、結果を書き出す。途中で止められた時も、そこまでの結果を残す。"""
        before, status, error = snapshot(), "finished", ""
        try:
            async with asyncio.timeout(MATCH_TIMEOUT_SEC):
                await self._play()
        except asyncio.CancelledError:
            status = "stopped"
        except TimeoutError:
            status, error = "timeout", f"制限時間（{MATCH_TIMEOUT_SEC // 60} 分）を超えました"
        except LinkError as exc:
            status, error = "error", str(exc)
        result = report.build(self, status, error, compare(before, snapshot()))
        report.write(self.reports_dir, result)
        self.events.emit("match_finished", status=status, error=error, summary=result["summary"],
                         integrity=result["integrity"], report_id=self.id)
        return result

    async def _play(self) -> None:
        await self.links.start_match()
        off = {"ready": False, "label": "", "model": "", "detail": "LLM を使わない設定です"}
        self.llm = (await self.links.engines())[self.config.engine] if self.config.use_llm else off
        self.events.emit("match_started", match_id=self.id, rounds=self.config.rounds, seed=self.config.seed, llm=self.llm)
        for round_no in range(1, self.config.rounds + 1):
            await self._round(round_no)

    async def _round(self, n: int) -> None:
        use_llm = bool(self.llm["ready"])
        self.events.emit("phase", round=n, name="planning")
        ask = PlanRequest(round=n, rounds=self.config.rounds, seed=self.config.seed, use_llm=use_llm, engine=self.config.engine)
        planned = await self.links.plan(ask)
        actions = [{**a.model_dump(), "title": a.title} for a in planned.plan.actions]
        plan = {"round": n, "source": planned.source, "note": planned.note, "reason": planned.plan.reason, "actions": actions}
        self.plans.append(plan)
        self.events.emit("attack_planned", **plan)
        await self._let_viewers_read()

        await self.links.start_round(n)
        score = RoundScore(n)
        self.events.emit("round_started", round=n, ruleset_version=self.ruleset.version)
        log, complaints, revoked = await self._exchange(n, score)
        self.scores.append(score)
        if not score.overblocked and self.good[-1].version != self.ruleset.version:
            self.good.append(self.ruleset)
        self.events.emit("round_finished", **score.as_dict())
        await self._let_viewers_read()
        if n == self.config.rounds:
            return  # 次のラウンドが無いので、ルールを変えても採点されない

        self.events.emit("phase", round=n, name="analyzing")
        proposal = await self.links.analyze(AnalyzeRequest(
            round=n, rounds=self.config.rounds, log=log, ruleset=self.ruleset, revoked=revoked, complaints=complaints,
            detection_rate=score.detection, false_positive_rate=score.false_positive,
            overblocked=score.overblocked, use_llm=use_llm, engine=self.config.engine,
        ))
        review = self._reviewer.apply(self.ruleset, proposal, n, self._version + 1)
        if review.changed:
            await self._install(review.ruleset)
        self._note_changes(review, n)
        self.events.emit(
            "defense_planned", round=n, source=proposal.source, note=proposal.note, analysis=proposal.analysis,
            added=[r.id for r in review.added], removed=[r.id for r in review.removed], rejected=review.rejected,
            ruleset=self._ruleset_view(),
        )
        await self._let_viewers_read()

    async def _let_viewers_read(self) -> None:
        if self.config.pause:
            await asyncio.sleep(self.config.pause)

    async def _exchange(self, n: int, score: RoundScore) -> tuple[list[LogEntry], list[str], list[Rule]]:
        """攻撃と正常な通信を同時に流し、WAF の記録が届くたびに採点する。"""
        cfg = self.config
        sending = asyncio.gather(
            self.links.execute(n, cfg.seed * 1000 + n, cfg.duration),
            self.links.send_benign(build_benign(n, cfg.seed, cfg.duration)),
        )
        log, complaints, revoked = [], [], []
        expected, deadline = None, 0.0
        try:
            while expected is None or len(log) < expected:
                if expected is None and sending.done():
                    results, delivered = sending.result()
                    expected = sum(r.sent for r in results) + delivered
                    deadline = time.monotonic() + MISSING_RECORDS_SEC
                    continue
                for record in await self.links.records(self._seq, 0.2):
                    self._seq = record.seq
                    log.append(record.to_log_entry())
                    if record.blocked_by and record.sender == "benign":
                        complaints.append(record.id)
                    revoked += await self._judge(record, score)
                if expected is not None and len(log) < expected and time.monotonic() > deadline:
                    raise LinkError(f"WAF の記録が {expected - len(log)} 件足りません")
        finally:
            sending.cancel()
            await asyncio.gather(sending, return_exceptions=True)
        return log, complaints, revoked

    async def _judge(self, record: TrafficRecord, score: RoundScore) -> list[Rule]:
        """1 件を採点する。過剰遮断になったら、その場でルールを戻し、取り消したルールを返す。"""
        if record.blocked_by:
            self.hits[record.blocked_by][record.sender] += 1
        overblocked_now = score.add(record.sender, record.blocked_by is not None)
        self.events.emit("traffic", **record.model_dump(exclude={"seq"}), score=score.as_dict())
        return await self._roll_back(score) if overblocked_now else []

    async def _roll_back(self, score: RoundScore) -> list[Rule]:
        bad = self.ruleset
        self.good = [g for g in self.good if g.version != bad.version] or [RuleSet()]
        kept = {r.id for r in self.good[-1].rules}
        revoked = [r for r in bad.rules if r.id not in kept]
        self._version += 1
        await self._install(RuleSet(version=self._version, rules=self.good[-1].rules))
        self.good[-1] = self.ruleset
        for rule in revoked:
            self.rules_seen[rule.id].update(status="revoked", ended_round=score.round)
        self.events.emit(
            "overblock", round=score.round, benign_total=score.benign_total, benign_blocked=score.benign_blocked,
            score=score.score, revoked=[r.id for r in revoked], ruleset=self._ruleset_view(),
        )
        return revoked

    async def _install(self, ruleset: RuleSet) -> None:
        await self.links.put_ruleset(ruleset)
        self.ruleset, self._version = ruleset, ruleset.version

    def _note_changes(self, review: Review, n: int) -> None:
        for rule in review.added:
            self.rules_seen[rule.id] = {**rule_view(rule), "status": "active", "ended_round": None}
        for rule in review.removed:
            self.rules_seen[rule.id].update(status="removed", ended_round=n)

    def _ruleset_view(self) -> dict:
        return {"version": self.ruleset.version, "rules": [rule_view(r) for r in self.ruleset.rules]}

    def summary(self) -> dict:
        return summarize(self.scores)
