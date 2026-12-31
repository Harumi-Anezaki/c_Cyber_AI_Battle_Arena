"""プロセス全体の監視。監視は解除できないので、別プロセスで試す。

接続の相手は、テスト自身が 127.0.0.1 に開いた待ち受けだけ。外部へは送らない。
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

PROBE = r'''
import asyncio, json, os, socket, subprocess, sys
from pathlib import Path
from arena.shared import process_guard, topology

role, work = sys.argv[1], Path(sys.argv[2])
listener, stranger = (socket.create_server(("127.0.0.1", 0)) for _ in range(2))
ok, ng = listener.getsockname(), stranger.getsockname()
# 許可した相手のポートを、このテストの待ち受けに差し替える
topology.OUTBOUND, topology.PORTS = {role: ("llm_gateway",)}, {"llm_gateway": ok[1]}
loop = asyncio.SelectorEventLoop()
process_guard.arm(role, topology.Mode.NATIVE, work / "reports" if role == "referee" else None)

def attempt(action):
    try:
        action()
        return "ok"
    except Exception as exc:
        return type(exc).__name__

async def dial(address):
    _, writer = await asyncio.open_connection(*address)
    writer.close()

def udp():
    socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ng)

(work / "target.py").exists()
print(json.dumps({
    "allowed_socket": attempt(lambda: socket.create_connection(ok, 2).close()),
    "allowed_asyncio": attempt(lambda: loop.run_until_complete(dial(ok))),
    "other_socket": attempt(lambda: socket.create_connection(ng, 2).close()),
    "other_asyncio": attempt(lambda: loop.run_until_complete(dial(ng))),
    "proactor_loop": attempt(lambda: asyncio.ProactorEventLoop()) if sys.platform == "win32" else "ForbiddenTargetError",
    "dns": attempt(lambda: socket.getaddrinfo("example.com", 80)),
    "udp": attempt(udp),
    "spawn": attempt(lambda: subprocess.run([sys.executable, "-c", ""])),
    "shell": attempt(lambda: os.system("exit 0")),
    "write": attempt(lambda: (work / "target.py").write_text("changed")),
    "low_level_write": attempt(lambda: os.close(os.open(work / "target.py", os.O_WRONLY | os.O_APPEND))),
    "delete": attempt(lambda: os.remove(work / "target.py")),
    "rename": attempt(lambda: os.rename(work / "target.py", work / "reports" / "x.py")),
    "escape": attempt(lambda: (work / "reports" / ".." / "target.py").write_text("changed")),
    "report": attempt(lambda: (work / "reports" / "r.txt").write_text("result")),
    "read": attempt(lambda: (work / "target.py").read_text()),
}))
'''


def probe(role: str, work: Path) -> dict[str, str]:
    (work / "reports").mkdir()
    (work / "target.py").write_text("original")
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, "-c", PROBE, role, str(work)], capture_output=True, text=True,
                          cwd=ROOT, env=env, timeout=40, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    assert (work / "target.py").read_text() == "original"
    return json.loads(done.stdout)


@pytest.mark.parametrize("role", ["defender", "attacker", "referee"])
def test_everything_not_allowed_raises(role, tmp_path):
    result = probe(role, tmp_path)
    assert {result.pop(k) for k in ("allowed_socket", "allowed_asyncio", "read")} == {"ok"}
    assert result.pop("report") == ("ok" if role == "referee" else "ForbiddenOperationError")
    network = {k: result.pop(k) for k in ("other_socket", "other_asyncio", "proactor_loop", "dns", "udp")}
    assert set(network.values()) == {"ForbiddenTargetError"}, network
    assert set(result.values()) == {"ForbiddenOperationError"}, result


def test_every_service_starts_through_the_guarded_runner():
    """監視を付けずに待ち受けを始めるサービスが無いこと。"""
    for app in (ROOT / "arena").glob("*/app.py"):
        text = app.read_text(encoding="utf-8")
        assert "run_services(" in text and "uvicorn" not in text, app
    runner = (ROOT / "arena/shared/service.py").read_text(encoding="utf-8")
    assert "loop_factory=asyncio.SelectorEventLoop" in runner and "process_guard.arm(" in runner
