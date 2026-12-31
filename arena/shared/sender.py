"""決めた時刻表どおりに、WAF へ通信を送る。攻撃側と、審判の正常な通信の両方が使う。"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import quote, urlencode

import httpx

from arena.shared.limits import SEND_CONCURRENCY
from arena.shared.locked_client import LockedClient

CLIENT_IP_HEADER = "X-Arena-Client-IP"
VERDICT_HEADER = "X-Arena-Verdict"


@dataclass(frozen=True)
class PlannedRequest:
    at: float  # 送り始めからの秒数
    method: str
    path: str
    client_ip: str
    user_agent: str
    params: dict[str, str] = field(default_factory=dict)
    json: dict[str, str] | None = None
    session: str = ""
    admin_token: str = ""
    group: int = 0  # どの作戦の通信か（送り主の集計用。WAF には送らない）

    @property
    def target(self) -> str:
        return self.path + (f"?{urlencode(self.params, quote_via=quote)}" if self.params else "")

    @property
    def headers(self) -> dict[str, str]:
        headers = {CLIENT_IP_HEADER: self.client_ip, "User-Agent": self.user_agent}
        if self.session:
            headers["X-Session"] = self.session
        if self.admin_token:
            headers["X-Admin-Token"] = self.admin_token
        return headers


async def send_all(
    client: LockedClient,
    requests: list[PlannedRequest],
    limit: int,
    on_sent: Callable[[PlannedRequest, bool], None] | None = None,
) -> int:
    """全件を送り、届いた件数を返す。on_sent には、遮断されたかどうかを渡す。"""
    if len(requests) > limit:
        raise ValueError(f"1 ラウンドの上限 {limit} 件を超えています（{len(requests)} 件）")
    slots = asyncio.Semaphore(SEND_CONCURRENCY)
    loop = asyncio.get_running_loop()
    start = loop.time()
    delivered = 0

    async def send(request: PlannedRequest) -> None:
        nonlocal delivered
        await asyncio.sleep(max(0.0, request.at - (loop.time() - start)))
        async with slots:
            try:
                response = await client.request(
                    request.method, request.target, headers=request.headers, json=request.json
                )
            except httpx.HTTPError:
                return
        delivered += 1
        if on_sent:
            on_sent(request, response.headers.get(VERDICT_HEADER) == "block")

    async with asyncio.TaskGroup() as group:
        for request in requests:
            group.create_task(send(request))
    return delivered
