"""Claude Code の窓口。llm_gateway から届いた質問を、裏で Claude Code に渡し、答えを返す。

PC の外と通信するのは、ここから起動した Claude Code だけ。このプロセス自身は、どこへも接続できない。
プロセスを起動する権限を launcher の外に出さないよう、ほかのサービスとは別の、このフォルダに置く。
"""

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from arena.launcher.claude_cli import ClaudeCli, ClaudeError
from arena.shared.auth import CLAUDE_KEY, key_checker, load_key
from arena.shared.limits import LLM_MAX_PROMPT_CHARS, LLM_MAX_SYSTEM_CHARS


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    system: str = Field(max_length=LLM_MAX_SYSTEM_CHARS)
    user: str = Field(max_length=LLM_MAX_PROMPT_CHARS)
    json_schema: dict = Field(alias="schema")


def create_app(api_key: str, cli: ClaudeCli) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        cli.stop()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    guard = [Depends(key_checker(api_key))]

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/status", dependencies=guard)
    async def status():
        problem = await asyncio.to_thread(cli.problem)
        return {"ready": not problem, "detail": problem}

    @app.post("/ask", dependencies=guard)
    async def ask(question: Question):
        try:
            return {"answer": await asyncio.to_thread(cli.ask, question.system, question.user, question.json_schema)}
        except ClaudeError as exc:
            raise HTTPException(502, str(exc)) from None

    return app


def main() -> None:
    from arena.shared.service import run_services

    program = Path(os.environ["CLAUDE_PATH"])
    cli = ClaudeCli(program, os.environ["CLAUDE_MODEL"], Path(os.environ["CLAUDE_WORKDIR"]))
    run_services("claude_bridge", {"claude_bridge": create_app(load_key(CLAUDE_KEY), cli)}, runnable=program)


if __name__ == "__main__":
    main()
