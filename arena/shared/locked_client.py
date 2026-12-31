"""宛先を固定した HTTP クライアント。

外へ送る処理は、必ずここを通る。呼び出し側が渡せるのはパスとクエリだけで、ホストは選べない。
"""

from typing import Any
from urllib.parse import urlsplit

import httpx

from arena.shared.errors import ForbiddenTargetError
from arena.shared.topology import Endpoint, Mode, current_mode, endpoint, outbound


def assert_destination(url: str, allowed: Endpoint) -> None:
    """URL の宛先が allowed と完全に一致しなければ例外にする。

    文字列どうしを比べるだけで、名前解決や表記の読み替えはしない。
    そのため localhost や 127.1 のような別表記も拒否される。
    """
    try:
        parts = urlsplit(url)
        actual = (parts.scheme, parts.hostname, parts.port)
        has_userinfo = parts.username is not None or parts.password is not None
    except ValueError as exc:
        raise ForbiddenTargetError(f"宛先を解釈できません: {url!r}") from exc
    if has_userinfo or actual != ("http", allowed.host, allowed.port):
        raise ForbiddenTargetError(f"許可していない宛先です: {url!r}（許可: {allowed.origin}）")


class LockedTransport(httpx.AsyncBaseTransport):
    """送信の直前に、もう一度宛先を確かめる。"""

    def __init__(self, allowed: Endpoint, inner: httpx.AsyncBaseTransport | None = None):
        self._allowed = allowed
        self._inner = inner or httpx.AsyncHTTPTransport(trust_env=False)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        assert_destination(str(request.url), self._allowed)
        if request.headers.get("host") != f"{self._allowed.host}:{self._allowed.port}":
            raise ForbiddenTargetError("Host ヘッダが宛先と一致しません")
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


class LockedClient:
    """1 つの相手とだけ通信するクライアント。"""

    def __init__(
        self,
        role: str,
        destination: str,
        *,
        headers: dict[str, str] | None = None,
        timeout: float = 10.0,
        mode: Mode | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        mode = mode or current_mode()
        if destination not in outbound(role, mode):
            raise ForbiddenTargetError(f"{role} から {destination} への接続は許可していません")
        self._endpoint = endpoint(destination, mode)
        self._client = httpx.AsyncClient(
            transport=LockedTransport(self._endpoint, transport),
            headers=headers,
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,  # HTTP_PROXY などで外部を経由させない
        )

    def _url(self, target: str) -> httpx.URL:
        if not target.startswith("/") or target.startswith("//") or "\\" in target:
            raise ForbiddenTargetError(f"パスだけを指定してください: {target!r}")
        if not target.isascii():
            raise ForbiddenTargetError("パスとクエリは、パーセント符号化して渡してください")
        return httpx.URL(self._endpoint.origin).copy_with(raw_path=target.encode("ascii"))

    async def request(self, method: str, target: str, **kwargs: Any) -> httpx.Response:
        return await self._client.request(method, self._url(target), **kwargs)

    def stream(self, method: str, target: str, **kwargs: Any):
        return self._client.stream(method, self._url(target), **kwargs)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "LockedClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()
