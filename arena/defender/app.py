"""防衛側エージェント。

審判からログを受け取り、ルール案（JSON）を返すだけ。自分から WAF・標的・審判へ接続することはない。
"""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from arena.defender.planner import make_proposal
from arena.shared.auth import key_checker, load_key
from arena.shared.llm_client import LLMClient
from arena.shared.messages import AnalyzeRequest
from arena.shared.rules import Proposal


def create_app(api_key: str, llm: LLMClient) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await llm.aclose()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.post("/analyze", dependencies=[Depends(key_checker(api_key))])
    async def analyze(ask: AnalyzeRequest) -> Proposal:
        return await make_proposal(ask, llm)

    return app


def main() -> None:
    from arena.shared.service import run_services

    run_services("defender", {"defender": create_app(load_key("DEFENDER_API_TOKEN"), LLMClient("defender"))})
