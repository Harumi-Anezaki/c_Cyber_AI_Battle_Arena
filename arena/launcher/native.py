"""Docker なし版の起動。各サービスを、別々のプロセスとして 127.0.0.1 で動かす。

鍵は起動のたびに作り、必要なプロセスの環境変数にだけ渡す（ファイルには残さない）。
"""

import asyncio
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

from arena.launcher import claude_cli
from arena.shared.auth import CLAUDE_KEY, KEY_NAMES, KEYS_BY_ROLE, new_key
from arena.shared.locked_client import LockedClient
from arena.shared.service import PARENT_PIPE_ENV
from arena.shared.topology import LOOPBACK, PORTS, Mode

ROOT = Path(__file__).resolve().parents[2]
START_TIMEOUT_SEC = 90  # メモリ不足などで PC が重いと、起動だけで 1 分近くかかることがある
STOP_TIMEOUT_SEC = 6
# 起動の確認に使うポート。WAF は管理用のポートで、標的まで通るかも確かめる
HEALTH = {"target": "target", "waf": "waf_admin", "llm_gateway": "llm_gateway", "attacker": "attacker",
          "defender": "defender", "referee": "referee", "ui_proxy": "ui", "claude_bridge": "claude_bridge"}
_MODULES = {role: f"arena.{role}" for role in HEALTH} | {"claude_bridge": "arena.launcher.claude_bridge"}
# 子プロセスに引き継ぐ環境変数。ほかのアプリの APIキーなどは渡さない
_INHERIT = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME", "LANG", "LC_ALL")
# Claude Code が、保存済みのログインを見つけるのに要るもの。窓口のプロセスにだけ渡す
_INHERIT_CLAUDE = ("USERPROFILE", "APPDATA", "LOCALAPPDATA", "USER", "LOGNAME", "CLAUDE_CONFIG_DIR")


class LaunchError(RuntimeError):
    """起動できなかった。"""


def _base_env(names: tuple[str, ...]) -> dict[str, str]:
    env = {name: os.environ[name] for name in names if name in os.environ}
    return env | {"ARENA_MODE": Mode.NATIVE.value, PARENT_PIPE_ENV: "1", "PYTHONUTF8": "1"}


def child_env(role: str, keys: dict[str, str], extra: dict[str, str]) -> dict[str, str]:
    env = _base_env(_INHERIT) | {name: keys[name] for name in KEYS_BY_ROLE[role]}
    return env | (extra if role == "llm_gateway" else {})


def bridge_env(key: str, model: str, program: Path | None, workdir: str) -> dict[str, str]:
    """Claude Code の窓口に渡す環境変数。ほかのサービスの鍵は渡さない。"""
    return _base_env(_INHERIT + _INHERIT_CLAUDE) | {
        CLAUDE_KEY: key, "CLAUDE_MODEL": model, "CLAUDE_PATH": str(program or ""), "CLAUDE_WORKDIR": workdir,
    }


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

    def __init__(self, provider: str = "", model: str = "", claude_model: str = "", modules: dict[str, str] | None = None):
        self._llm = {k: v for k, v in {"LLM_PROVIDER": provider, "LLM_MODEL": model}.items() if v}
        self._claude_model = claude_model or claude_cli.DEFAULT_MODEL
        self._claude = claude_cli.find()
        self._modules = _MODULES | (modules or {})
        if self._claude is None and "claude_bridge" not in (modules or {}):
            del self._modules["claude_bridge"]
        self._workdir = ""  # Claude Code を動かす、空のフォルダ
        self.processes: dict[str, subprocess.Popen] = {}

    def __enter__(self) -> "NativeArena":
        if ports := busy_ports():
            raise LaunchError(f"ポート {'、'.join(map(str, ports))} が使われています。前の試合が残っていないか確認してください")
        keys, bridge_key = {name: new_key() for name in KEY_NAMES}, new_key()
        extra = {**self._llm, "CLAUDE_MODEL": self._claude_model}
        if "claude_bridge" in self._modules:
            extra[CLAUDE_KEY] = bridge_key
        self._workdir = tempfile.mkdtemp(prefix="arena-claude-")
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)  # Ctrl+C は起動元だけで受け取る
        try:
            for role, module in self._modules.items():
                env = (bridge_env(bridge_key, self._claude_model, self._claude, self._workdir) if role == "claude_bridge"
                       else child_env(role, keys, extra))
                self.processes[role] = subprocess.Popen(
                    [sys.executable, "-m", module], cwd=ROOT, env=env, stdin=subprocess.PIPE, creationflags=flags,
                )
            asyncio.run(self._wait_until_ready())
        except BaseException:
            self.stop()
            raise
        return self

    def __exit__(self, *_: object) -> None:
        self.stop()

    async def _wait_until_ready(self) -> None:
        waiting = {role: HEALTH[role] for role in self.processes}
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
        if self._workdir:
            shutil.rmtree(self._workdir, ignore_errors=True)
