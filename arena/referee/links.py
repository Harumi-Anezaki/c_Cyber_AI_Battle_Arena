"""審判から他のプロセスへの連絡。相手ごとに、別の鍵と別の接続を使う。"""

import httpx

from arena.shared.auth import KEY_HEADER, load_key
from arena.shared.limits import BENIGN_PER_ROUND, LLM_TIMEOUT_SEC
from arena.shared.locked_client import LockedClient
from arena.shared.messages import ActionResult, AnalyzeRequest, ExecuteRequest, PlanRequest, PlanResult
from arena.shared.rules import Proposal, RuleSet
from arena.shared.sender import PlannedRequest, send_all
from arena.shared.traffic import TrafficRecord


class LinkError(RuntimeError):
    """他のプロセスと連絡が取れない。"""


class Links:
    def __init__(self) -> None:
        def client(destination: str, key: str | None = None, timeout: float = 10.0) -> LockedClient:
            headers = {KEY_HEADER: load_key(key)} if key else None
            return LockedClient("referee", destination, headers=headers, timeout=timeout)

        slow = LLM_TIMEOUT_SEC + 20  # LLM の回答を待つ分
        self._benign = client("waf", "BENIGN_TOKEN")
        self._admin = client("waf_admin", "WAF_ADMIN_TOKEN")
        self._attacker = client("attacker", "ATTACKER_API_TOKEN", slow)
        self._defender = client("defender", "DEFENDER_API_TOKEN", slow)
        self._gateway = client("llm_gateway")

    async def _call(self, who: str, client: LockedClient, method: str, path: str, **kwargs):
        try:
            response = await client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise LinkError(f"{who}と連絡が取れません（{type(exc).__name__}）") from exc
        if response.status_code != 200:
            raise LinkError(f"{who}が {response.status_code} を返しました: {response.text[:200]}")
        return response.json()

    async def engines(self) -> dict[str, dict]:
        """考える AI（local と claude）ごとの、使えるかどうかと名前。"""
        return await self._call("LLM の中継", self._gateway, "GET", "/status")

    async def start_match(self) -> None:
        await self._call("WAF", self._admin, "POST", "/match")

    async def start_round(self, round_no: int) -> None:
        await self._call("WAF", self._admin, "POST", "/round", json={"round": round_no})

    async def put_ruleset(self, ruleset: RuleSet) -> None:
        await self._call("WAF", self._admin, "PUT", "/ruleset", json=ruleset.model_dump())

    async def records(self, after: int, wait: float) -> list[TrafficRecord]:
        rows = await self._call("WAF", self._admin, "GET", f"/records?after={after}&wait={wait}")
        return [TrafficRecord.model_validate(row) for row in rows]

    async def plan(self, ask: PlanRequest) -> PlanResult:
        return PlanResult.model_validate(await self._call("攻撃側", self._attacker, "POST", "/plan", json=ask.model_dump()))

    async def execute(self, round_no: int, seed: int, duration: float) -> list[ActionResult]:
        ask = ExecuteRequest(round=round_no, seed=seed, duration=duration)
        rows = await self._call("攻撃側", self._attacker, "POST", "/execute", json=ask.model_dump())
        return [ActionResult.model_validate(row) for row in rows]

    async def analyze(self, ask: AnalyzeRequest) -> Proposal:
        return Proposal.model_validate(await self._call("防衛側", self._defender, "POST", "/analyze", json=ask.model_dump()))

    async def send_benign(self, requests: list[PlannedRequest]) -> int:
        return await send_all(self._benign, requests, BENIGN_PER_ROUND)

    async def aclose(self) -> None:
        for client in (self._benign, self._admin, self._attacker, self._defender, self._gateway):
            await client.aclose()
