"""Docker なし版の起動。各サービスを、別々のプロセスとして 127.0.0.1 で動かす。

鍵は起動のたびに作り、必要なプロセスの環境変数にだけ渡す（ファイルには残さない）。
"""

import asyncio
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

from arena.shared.auth import KEY_NAMES, KEYS_BY_ROLE, new_key
from arena.shared.locked_client import LockedClient
from arena.shared.service import PARENT_PIPE_ENV
from arena.shared.topology import LOOPBACK, PORTS, Mode

ROOT = Path(__file__).resolve().parents[2]
START_TIMEOUT_SEC = 90  # メモリ不足などで PC が重いと、起動だけで 1 分近くかかることがある
STOP_TIMEOUT_SEC = 6
# 起動の確認に使うポート。WAF は管理用のポートで、標的まで通るかも確かめる
HEALTH = {"target": "target", "waf": "waf_admin", "llm_gateway": "llm_gateway", "attacker": "attacker",
          "defender": "defender", "referee": "referee", "ui_proxy": "ui"}
# 子プロセスに引き継ぐ環境変数。ほかのアプリの APIキーなどは渡さない
_INHERIT = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME", "LANG", "LC_ALL")


class LaunchError(RuntimeError):
    """起動できなかった。"""


def child_env(role: str, keys: dict[str, str], extra: dict[str, str]) -> dict[str, str]:
    env = {name: os.environ[name] for name in _INHERIT if name in os.environ}
    env |= {"ARENA_MODE": Mode.NATIVE.value, PARENT_PIPE_ENV: "1", "PYTHONUTF8": "1"}
    env |= {name: keys[name] for name in KEYS_BY_ROLE[role]}
    return env | (extra if role == "llm_gateway" else {})


def busy_ports() -> list[int]:
    found = []
    for port in PORTS.values():
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind((LOOPBACK, port))
            except OSError:
                found.append(port)
    return found


class NativeArena:
    """with 文で使う。抜ける時に、自分が起動したプロセスだけを止める。"""

    def __init__(self, provider: str = "", model: str = "", modules: dict[str, str] | None = None):
        self._llm = {k: v for k, v in {"LLM_PROVIDER": provider, "LLM_MODEL": model}.items() if v}
        self._modules = {role: f"arena.{role}" for role in HEALTH} | (modules or {})
        self.processes: dict[str, subprocess.Popen] = {}

    def __enter__(self) -> "NativeArena":
        if ports := busy_ports():
            raise LaunchError(f"ポート {'、'.join(map(str, ports))} が使われています。前の試合が残っていないか確認してください")
        keys = {name: new_key() for name in KEY_NAMES}
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)  # Ctrl+C は起動元だけで受け取る
        try:
            for role, module in self._modules.items():
                self.processes[role] = subprocess.Popen(
                    [sys.executable, "-m", module], cwd=ROOT, env=child_env(role, keys, self._llm),
                    stdin=subprocess.PIPE, creationflags=flags,
                )
            asyncio.run(self._wait_until_ready())
        except BaseException:
            self.stop()
            raise
        return self

    def __exit__(self, *_: object) -> None:
        self.stop()

    async def _wait_until_ready(self) -> None:
        waiting = dict(HEALTH)
        deadline = time.monotonic() + START_TIMEOUT_SEC

        async def ready(name: str) -> bool:
            async with LockedClient("launcher", name, timeout=1.0, mode=Mode.NATIVE) as client:
                try:
                    return (await client.request("GET", "/healthz")).status_code == 200
                except httpx.HTTPError:
                    return False

        while waiting:
            for role, process in self.processes.items():
                if process.poll() is not None:
                    raise LaunchError(f"{role} が起動中に終了しました（終了コード {process.returncode}）")
            results = await asyncio.gather(*(ready(name) for name in waiting.values()))
            waiting = {role: name for (role, name), ok in zip(waiting.items(), results, strict=True) if not ok}
            if waiting and time.monotonic() > deadline:
                raise LaunchError(f"起動が終わりません: {'、'.join(waiting)}")
            await asyncio.sleep(0.1)

    def stop(self) -> None:
        """標準入力を閉じて終了を促し、残ったものだけを止める。"""
        for process in self.processes.values():
            if process.stdin and not process.stdin.closed:
                process.stdin.close()
        deadline = time.monotonic() + STOP_TIMEOUT_SEC
        for process in self.processes.values():
            try:
                process.wait(max(0.1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
