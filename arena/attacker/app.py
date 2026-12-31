"""攻撃側エージェント。作戦を選び、WAF へ送る。送信先は locked_client で WAF に固定されている。"""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException

from arena.attacker.planner import make_plan
from arena.attacker.scenarios import build_requests
from arena.shared.auth import KEY_HEADER, key_checker, load_key
from arena.shared.limits import ATTACKS_PER_ROUND_MAX
from arena.shared.llm_client import LLMClient
from arena.shared.locked_client import LockedClient
from arena.shared.messages import ActionResult, ExecuteRequest, PlanRequest, PlanResult
from arena.shared.sender import PlannedRequest, send_all


def create_app(api_key: str, waf: LockedClient, llm: LLMClient) -> FastAPI:
    history: list[ActionResult] = []
    current: dict[int, PlanResult] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await waf.aclose()
        await llm.aclose()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    guard = [Depends(key_checker(api_key))]

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.post("/plan", dependencies=guard)
    async def plan(ask: PlanRequest) -> PlanResult:
        if ask.round == 1:
            history.clear()
        result = await make_plan(ask, history, llm)
        current.clear()
        current[ask.round] = result
        return result

    @app.post("/execute", dependencies=guard)
    async def execute(ask: ExecuteRequest) -> list[ActionResult]:
        """直前に自分で立てた作戦だけを実行する。"""
        result = current.pop(ask.round, None)
        if result is None:
            raise HTTPException(409, "このラウンドの作戦がありません")
        actions = result.plan.actions
        sent, blocked = [0] * len(actions), [0] * len(actions)

        def count(request: PlannedRequest, was_blocked: bool) -> None:
            sent[request.group] += 1
            blocked[request.group] += was_blocked

        await send_all(waf, build_requests(result.plan, ask.seed, ask.duration), ATTACKS_PER_ROUND_MAX, count)
        results = [
            ActionResult(round=ask.round, action=a, sent=sent[i], blocked=blocked[i]) for i, a in enumerate(actions)
        ]
        history.extend(results)
        return results

    return app


def main() -> None:
    from arena.shared.service import run_services

    waf = LockedClient("attacker", "waf", headers={KEY_HEADER: load_key("ATTACK_TOKEN")})
    run_services("attacker", {"attacker": create_app(load_key("ATTACKER_API_TOKEN"), waf, LLMClient("attacker"))})
