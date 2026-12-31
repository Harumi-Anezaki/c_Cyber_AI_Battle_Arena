"""各サービスの共通の起動処理。"""

import asyncio
import contextlib
import os
import signal
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import uvicorn

from arena.shared import process_guard
from arena.shared.topology import LOOPBACK, PORTS, Mode, current_mode

PARENT_PIPE_ENV = "ARENA_PARENT_PIPE"


class _Server(uvicorn.Server):
    """終了の合図は run_services でまとめて扱うので、uvicorn 側の登録を止める。"""

    @contextlib.contextmanager
    def capture_signals(self):
        yield


def _stop_when_parent_exits(stop: Callable[..., None]) -> None:
    """起動元が終わると標準入力が閉じる。それを合図に終了し、プロセスを残さない。"""
    with contextlib.suppress(OSError, ValueError):
        while sys.stdin.buffer.read(1024):
            pass
    stop()


async def _serve_all(servers: list[_Server]) -> None:
    await asyncio.gather(*(server.serve() for server in servers))


def run_services(role: str, apps: dict[str, Any], writable: Path | None = None, runnable: Path | None = None) -> None:
    """apps（ポート名 → ASGI アプリ）を 1 つのプロセスで動かす。

    writable は書き込んでよいフォルダ、runnable は起動してよい実行ファイル。どちらも、指定しなければ何もできない。
    """
    mode = current_mode()
    host = LOOPBACK if mode is Mode.NATIVE else "0.0.0.0"
    servers = [
        _Server(uvicorn.Config(
            app, host=host, port=PORTS[port_name], log_level="warning", access_log=False,
            ws="none", http="h11", server_header=False, timeout_graceful_shutdown=2,
        ))
        for port_name, app in apps.items()
    ]

    def stop(*_: object) -> None:
        for server in servers:
            server.should_exit = True

    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)
    if os.environ.get(PARENT_PIPE_ENV) == "1":
        threading.Thread(target=_stop_when_parent_exits, args=(stop,), daemon=True).start()

    # 監査フックが接続を捕まえられるよう、SelectorEventLoop に固定する。
    # Windows ではループの作成時に自分自身への接続が起きるため、監視はその後で有効にする。
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.get_loop()
        process_guard.arm(role, mode, writable, runnable)
        runner.run(_serve_all(servers))
