"""審判の受付。画面（ui_proxy）だけが使える。成績や正解ラベルを書き換える窓口は無い。"""

import asyncio
import random
from contextlib import asynccontextmanager
from pathlib import Path
from typing import get_args

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from arena.referee.events import EventLog
from arena.referee.links import LinkError, Links
from arena.referee.match import Match, MatchConfig
from arena.shared.auth import key_checker, load_key
from arena.shared.limits import ABSOLUTE_MAX_ROUNDS, ATTACKS_PER_ROUND_MAX, BENIGN_PER_ROUND, DEFAULT_ROUNDS, LLM_TIMEOUT_SEC
from arena.shared.messages import Engine

REPORTS_DIR = Path(__file__).resolve().parents[2] / "reports"


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rounds: int = Field(default=DEFAULT_ROUNDS, ge=1, le=ABSOLUTE_MAX_ROUNDS)
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    use_llm: bool = True
    engine: Engine = "local"
    duration: float = Field(default=4.0, ge=0.2, le=10.0)
    pause: float = Field(default=0.0, ge=0.0, le=5.0)


def create_app(links: Links, ui_key: str, reports_dir: Path = REPORTS_DIR) -> FastAPI:
    events = EventLog()
    running: asyncio.Task | None = None
    last_report: Path | None = None

    def busy() -> bool:
        return running is not None and not running.done()

    async def stop_running() -> None:
        if busy():
            running.cancel()
            await asyncio.wait([running], timeout=10)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await stop_running()
        await links.aclose()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    guard = [Depends(key_checker(ui_key))]

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/api/status", dependencies=guard)
    async def status():
        try:
            engines = await links.engines()
        except LinkError as exc:
            engines = {name: {"ready": False, "detail": str(exc)} for name in get_args(Engine)}
        limits = {"default_rounds": DEFAULT_ROUNDS, "max_rounds": ABSOLUTE_MAX_ROUNDS,
                  "attacks_per_round": ATTACKS_PER_ROUND_MAX, "benign_per_round": BENIGN_PER_ROUND, "llm_timeout": LLM_TIMEOUT_SEC}
        return {"running": busy(), "engines": engines, "limits": limits}

    @app.post("/api/match", dependencies=guard)
    async def start(ask: StartRequest):
        nonlocal running, last_report
        if busy():
            raise HTTPException(409, "試合が進行中です")
        seed = random.randrange(100_000) if ask.seed is None else ask.seed
        match = Match(MatchConfig(**{**ask.model_dump(), "seed": seed}), links, events, reports_dir)
        events.clear()
        last_report = reports_dir / match.id
        running = asyncio.create_task(match.run())
        return {"match_id": match.id, "seed": seed}

    @app.post("/api/match/stop", dependencies=guard)
    async def stop():
        await stop_running()
        return {"running": busy()}

    @app.get("/api/events", dependencies=guard)
    async def stream():
        return StreamingResponse(events.stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    @app.get("/api/report.{kind}", dependencies=guard)
    async def report_file(kind: str):
        if kind not in ("json", "md") or last_report is None or not (last_report / f"report.{kind}").is_file():
            raise HTTPException(404, "レポートはまだありません")
        return FileResponse(last_report / f"report.{kind}", filename=f"{last_report.name}.{kind}")

    return app


def main() -> None:
    from arena.shared.service import run_services

    REPORTS_DIR.mkdir(exist_ok=True)
    run_services("referee", {"referee": create_app(Links(), load_key("UI_API_TOKEN"))}, writable=REPORTS_DIR)
