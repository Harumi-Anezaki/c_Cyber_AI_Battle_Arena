"""画面の配信と、審判への中継。PC に公開されるのは、このプロセスの 1 ポートだけ。

ブラウザに鍵を渡さずに済むよう、審判への鍵はここで付ける。
"""

from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from arena.shared.auth import KEY_HEADER, load_key
from arena.shared.locked_client import LockedClient
from arena.shared.topology import PORTS

DIST_DIR = Path(__file__).resolve().parents[2] / "ui" / "dist"
ALLOWED_HOSTS = frozenset({f"127.0.0.1:{PORTS['ui']}", f"localhost:{PORTS['ui']}"})
_PASS_HEADERS = ("content-type", "content-disposition", "cache-control")
_SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
_NOT_BUILT = "画面がまだビルドされていません。npm --prefix ui ci と npm --prefix ui run build を実行してください"


def create_app(referee: LockedClient, dist: Path = DIST_DIR) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await referee.aclose()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def same_site_only(request: Request, call_next):
        """ほかの Web サイトのページから、この画面を通して操作されるのを防ぐ。"""
        origin = request.headers.get("origin")
        if request.headers.get("host") not in ALLOWED_HOSTS or (
            origin is not None and origin.removeprefix("http://") not in ALLOWED_HOSTS
        ):
            return JSONResponse({"detail": "この PC の画面からだけ使えます"}, status_code=403)
        response = await call_next(request)
        response.headers.update(_SECURITY_HEADERS)
        return response

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.api_route("/api/{path:path}", methods=["GET", "POST"])
    async def api(request: Request, path: str):
        headers = {"content-type": request.headers.get("content-type", "application/json")}
        context = referee.stream(
            request.method, f"/api/{path}", headers=headers, content=await request.body() or None,
            timeout=httpx.Timeout(20, read=60),  # 出来事の配信は、15 秒ごとに確認の行が届く
        )
        try:
            upstream = await context.__aenter__()
        except httpx.HTTPError:
            return JSONResponse({"detail": "審判と連絡が取れません"}, status_code=502)

        async def body():
            try:
                async for chunk in upstream.aiter_raw():
                    yield chunk
            except httpx.HTTPError:
                return  # 審判が終了した。画面は自動でつなぎ直す
            finally:
                await context.__aexit__(None, None, None)

        passed = {k: upstream.headers[k] for k in _PASS_HEADERS if k in upstream.headers}
        return StreamingResponse(body(), status_code=upstream.status_code, headers=passed)

    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True))
    else:
        @app.get("/")
        async def not_built():
            return JSONResponse({"detail": _NOT_BUILT}, status_code=503)

    return app


def main() -> None:
    from arena.shared.service import run_services

    run_services("ui_proxy", {"ui": create_app(LockedClient("ui_proxy", "referee", headers={KEY_HEADER: load_key("UI_API_TOKEN")}))})
