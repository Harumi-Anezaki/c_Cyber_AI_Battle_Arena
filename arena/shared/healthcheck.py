"""Docker の healthcheck 用。自分のコンテナの受付が動いているかを調べる。"""

import asyncio
import os
import sys

import httpx

from arena.shared.locked_client import LockedClient
from arena.shared.topology import Mode

# 受付のポート名が、サービス名と違うもの
_PORT_NAMES = {"waf": "waf_admin", "ui_proxy": "ui"}


async def healthy(service: str) -> bool:
    # 自分自身への確認なので、宛先は常にコンテナの中の 127.0.0.1
    async with LockedClient("launcher", _PORT_NAMES.get(service, service), timeout=2.0, mode=Mode.NATIVE) as client:
        try:
            return (await client.request("GET", "/healthz")).status_code == 200
        except httpx.HTTPError:
            return False


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(healthy(os.environ["SERVICE"])) else 1)
