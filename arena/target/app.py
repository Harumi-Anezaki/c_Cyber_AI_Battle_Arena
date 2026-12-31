"""標的になる模擬サイト。WAF だけが接続でき、直接のアクセスは鍵が無いので 403 になる。"""

import json
import logging
import sys
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from arena.shared.accounts import ADMIN_TOKEN, SESSION_PREFIX, USERS, session_of
from arena.shared.auth import KEY_HEADER, load_key, matches
from arena.shared.limits import MAX_BODY_BYTES
from arena.target import site

SIGNALS_HEADER = "X-Target-Signals"
CLIENT_IP_HEADER = "X-Forwarded-For"

log = logging.getLogger("arena.target")


def create_app(key: str) -> FastAPI:
    app = FastAPI(title="Arena mock site", docs_url=None, redoc_url=None, openapi_url=None)
    activity = site.Activity()

    def reply(request: Request, body: dict, status: int = 200, signals: list[str] | None = None) -> JSONResponse:
        found = list(dict.fromkeys([*request.state.signals, *(signals or [])]))
        log.info(json.dumps({"path": request.url.path, "status": status, "signals": found}, ensure_ascii=False))
        return JSONResponse(body, status_code=status, headers={SIGNALS_HEADER: ",".join(found)})

    @app.middleware("http")
    async def gate(request: Request, call_next):
        if request.url.path == "/healthz":
            return await call_next(request)
        if not matches(request.headers.get(KEY_HEADER), key):
            return JSONResponse({"error": "WAF を通してください"}, status_code=403)
        request.state.ip = request.headers.get(CLIENT_IP_HEADER, "")
        burst = activity.request(request.state.ip, time.monotonic())
        request.state.signals = ["request_burst"] if burst else []
        return await call_next(request)

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.post("/__reset")
    async def reset():
        activity.reset()
        return {"ok": True}

    @app.post("/api/login")
    async def login(request: Request):
        raw = (await request.body())[:MAX_BODY_BYTES]
        try:
            data = json.loads(raw)
            username, password = str(data["username"]), str(data["password"])
        except (ValueError, KeyError, TypeError):
            return reply(request, {"error": "入力の形式が違います"}, 400, ["bad_request"])
        signals = site.input_signals(username)
        if effect := site.simulated_effect(username):
            return reply(request, {"ok": True, "simulated_effect": effect}, 200, signals)
        if USERS.get(username) == password:
            return reply(request, {"ok": True, "session": session_of(username)}, 200, signals)
        signals.append("login_failed")
        if activity.login_failure(request.state.ip, time.monotonic()):
            signals.append("login_burst")
        return reply(request, {"ok": False, "error": "ログインできません"}, 401, signals)

    @app.get("/api/search")
    async def search(request: Request, q: str = ""):
        signals = site.input_signals(q)
        if effect := site.simulated_effect(q):
            return reply(request, {"items": list(site.ITEMS), "simulated_effect": effect}, 200, signals)
        words = q.lower().split()
        items = [item for item in site.ITEMS if any(w in item.lower() for w in words)]
        return reply(request, {"items": items}, 200, signals)

    @app.get("/api/settings")
    async def read_settings(request: Request, section: str = "profile"):
        signals = site.input_signals(section)
        if effect := site.simulated_effect(section):
            return reply(request, {"content": "（模擬の内容）", "simulated_effect": effect}, 200, signals)
        if not request.headers.get("x-session", "").startswith(SESSION_PREFIX):
            return reply(request, {"error": "ログインしてください"}, 401, [*signals, "no_session"])
        if section not in site.SETTINGS_SECTIONS:
            return reply(request, {"error": "その設定はありません"}, 404, signals)
        return reply(request, {"section": section, "content": site.SETTINGS_SECTIONS[section]}, 200, signals)

    @app.post("/api/settings")
    async def write_settings(request: Request):
        raw = (await request.body())[:MAX_BODY_BYTES]
        try:
            nickname = str(json.loads(raw)["nickname"])
        except (ValueError, KeyError, TypeError):
            return reply(request, {"error": "入力の形式が違います"}, 400, ["bad_request"])
        signals = site.input_signals(nickname)
        if effect := site.simulated_effect(nickname):
            return reply(request, {"saved": True, "simulated_effect": effect}, 200, signals)
        if not request.headers.get("x-session", "").startswith(SESSION_PREFIX):
            return reply(request, {"error": "ログインしてください"}, 401, [*signals, "no_session"])
        return reply(request, {"saved": True, "nickname": nickname}, 200, signals)

    @app.get("/admin/{page}")
    async def admin(request: Request, page: str):
        content = site.ADMIN_PAGES.get(f"/admin/{page}")
        if content is None:
            return reply(request, {"error": "ページがありません"}, 404)
        token = request.headers.get("x-admin-token", "")
        if token == ADMIN_TOKEN:
            return reply(request, content)
        # 守られていないサイトのふり。本来は拒否すべき通信に、架空の内容を返してしまう
        signal = "admin_bad_token" if token else "admin_without_token"
        return reply(request, {**content, "simulated_effect": "admin_exposure"}, 200, [signal])

    @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
    async def not_found(request: Request, path: str):
        return reply(request, {"error": "ページがありません"}, 404)

    return app


def main() -> None:
    from arena.shared.service import run_services

    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    run_services("target", {"target": create_app(load_key("TARGET_TOKEN"))})
