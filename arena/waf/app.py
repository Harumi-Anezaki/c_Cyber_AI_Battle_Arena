"""リバースプロキシ兼 WAF。標的への唯一の入口。

- 通信用（8701）: 攻撃側と審判だけが使える。鍵の種類で、攻撃か正常かを記録する。
- 管理用（8702）: 審判だけが使える。ルールの入れ替えと、記録の読み出しを受け付ける。
"""

import secrets
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from urllib.parse import unquote_plus

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from arena.shared.auth import KEY_HEADER, key_checker, load_key, matches
from arena.shared.limits import MAX_BODY_BYTES
from arena.shared.locked_client import LockedClient
from arena.shared.rules import RuleSet
from arena.shared.traffic import Sender, TrafficRecord
from arena.waf.engine import Engine, Inspected
from arena.waf.journal import Journal

CLIENT_IP_HEADER = "X-Arena-Client-IP"
VERDICT_HEADER = "X-Arena-Verdict"
SIGNALS_HEADER = "X-Target-Signals"
LOG_CHARS = 300
_FORWARD = ("user-agent", "content-type", "x-session", "x-admin-token")
_NO_STORE = {"Cache-Control": "no-store"}


@dataclass
class State:
    keys: dict[Sender, str]
    target: LockedClient
    engine: Engine = field(default_factory=Engine)
    journal: Journal = field(default_factory=Journal)
    round: int = 0
    started: float = field(default_factory=time.monotonic)


class RoundStart(BaseModel):
    round: int


def _mask(token: str) -> str:
    return f"{token[:4]}…（{len(token)}文字）" if token else ""


def _sender(state: State, key: str | None) -> Sender | None:
    for sender, expected in state.keys.items():
        if matches(key, expected):
            return sender
    return None


def create_data_app(state: State) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await state.target.aclose()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
    async def proxy(request: Request, path: str) -> Response:
        sender = _sender(state, request.headers.get(KEY_HEADER))
        client_ip = request.headers.get(CLIENT_IP_HEADER, "")
        if sender is None or not client_ip:
            return JSONResponse({"error": "試合の参加者ではありません"}, status_code=403)

        body = await request.body()
        if len(body) > MAX_BODY_BYTES:
            return JSONResponse({"error": "本文が大きすぎます"}, status_code=413)
        now = time.monotonic()
        raw_query = request.url.query
        item = Inspected(
            client_ip=client_ip,
            path=request.url.path,
            query=unquote_plus(raw_query),
            body=body.decode("utf-8", errors="replace"),
            headers={name: request.headers.get(name, "") for name in _FORWARD},
        )
        rule_id = state.engine.evaluate(item, now)
        signals: list[str] = []
        if rule_id is not None:
            response: Response = JSONResponse({"error": "WAF が遮断しました"}, status_code=403)
        else:
            response, signals = await _forward(state, request.method, item, raw_query, body)
            if 400 <= response.status_code < 500:
                state.engine.note_failure(item, now)

        state.journal.add(TrafficRecord(
            seq=state.journal.next_seq(), round=state.round, sender=sender,
            id=secrets.token_hex(5), at=round(now - state.started, 3), client_ip=client_ip,
            method=request.method, path=item.path, query=item.query[:LOG_CHARS], body=item.body[:LOG_CHARS],
            user_agent=item.headers["user-agent"][:120], admin_token=_mask(item.headers["x-admin-token"]),
            has_session=bool(item.headers["x-session"]), status=response.status_code,
            blocked_by=rule_id, signals=signals,
        ))
        response.headers[VERDICT_HEADER] = "block" if rule_id else "pass"
        return response

    return app


async def _forward(state: State, method: str, item: Inspected, raw_query: str, body: bytes) -> tuple[Response, list[str]]:
    """標的へ取り次ぐ。鍵と X-Arena-* は、記録にも標的の返事にも残さない。"""
    headers = {name: value for name, value in item.headers.items() if value}
    headers["X-Forwarded-For"] = item.client_ip
    target = item.path + (f"?{raw_query}" if raw_query else "")
    try:
        upstream = await state.target.request(method, target, headers=headers, content=body or None)
    except httpx.HTTPError as exc:
        return JSONResponse({"error": f"標的に接続できません: {type(exc).__name__}"}, status_code=502), []
    signals = [s for s in upstream.headers.get(SIGNALS_HEADER, "").split(",") if s]
    media = upstream.headers.get("content-type", "application/json")
    return Response(upstream.content, status_code=upstream.status_code, media_type=media, headers=_NO_STORE), signals


def create_admin_app(state: State, admin_key: str) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    guard = [Depends(key_checker(admin_key))]

    @app.get("/healthz")
    async def healthz():
        try:
            ok = (await state.target.request("GET", "/healthz")).status_code == 200
        except httpx.HTTPError:
            ok = False
        return JSONResponse({"ok": ok, "target": ok}, status_code=200 if ok else 503)

    @app.put("/ruleset", dependencies=guard)
    async def put_ruleset(ruleset: RuleSet):
        state.engine.load(ruleset)
        return {"version": ruleset.version}

    @app.post("/round", dependencies=guard)
    async def start_round(info: RoundStart):
        """回数の記録を消してから始める。前のラウンドの残りが、結果に影響しないようにするため。"""
        state.round, state.started = info.round, time.monotonic()
        state.engine.reset_counters()
        await state.target.request("POST", "/__reset")
        return {"round": info.round}

    @app.post("/match", dependencies=guard)
    async def start_match():
        state.journal.clear()
        state.round = 0
        state.engine.load(RuleSet())
        return {"ok": True}

    @app.get("/records", dependencies=guard)
    async def records(after: int = 0, wait: float = 0.0):
        found = await state.journal.wait_after(after, min(max(wait, 0.0), 5.0))
        return [r.model_dump() for r in found]

    return app


def build_state() -> State:
    target = LockedClient("waf", "target", headers={KEY_HEADER: load_key("TARGET_TOKEN")})
    return State(keys={"attack": load_key("ATTACK_TOKEN"), "benign": load_key("BENIGN_TOKEN")}, target=target)


def main() -> None:
    from arena.shared.service import run_services

    state = build_state()
    run_services("waf", {
        "waf": create_data_app(state),
        "waf_admin": create_admin_app(state, load_key("WAF_ADMIN_TOKEN")),
    })
