"""Claude Code で戦わせる時の安全制約。

Claude に渡すのは文章だけで、PC を操作する手段は渡さない。Claude Code を起動できるのも、専用の窓口だけ。
"""

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from arena.launcher import claude_cli
from arena.launcher.claude_bridge import create_app
from arena.launcher.native import bridge_env
from arena.shared.auth import CLAUDE_KEY, KEY_HEADER, KEY_NAMES
from arena.shared.errors import ForbiddenTargetError
from arena.shared.locked_client import LockedClient
from arena.shared.topology import OUTBOUND, Mode, allowed_endpoints, outbound

ROOT = Path(__file__).resolve().parents[2]
KEY = "k" * 43


def options(system: str = "s") -> list[str]:
    return claude_cli.command(Path("claude"), "sonnet", system, {"type": "object"})


def test_claude_gets_no_tools_no_settings_and_leaves_no_record():
    args = options()
    for name, value in (("--tools", ""), ("--setting-sources", ""), ("--permission-mode", "dontAsk")):
        assert args[args.index(name) + 1] == value
    assert {"--print", "--safe-mode", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"} <= set(args)
    loosening = ("dangerously", "allowed", "add-dir", "mcp-config", "plugin", "settings", "resume", "continue", "chrome", "bg", "cloud", "agent")
    assert not [a for a in args if a.startswith("--") and a != "--strict-mcp-config" and any(word in a for word in loosening)]


def test_text_from_the_arena_never_becomes_an_option():
    """指示文はオプションの値として、質問は標準入力で渡る。どちらも、オプションとして読まれない。"""
    args = options("--dangerously-skip-permissions")
    assert args[args.index("--dangerously-skip-permissions") - 1] == "--system-prompt"
    assert len(args) == len(options())


def test_claude_and_the_bridge_receive_no_keys_of_others(monkeypatch):
    others = ("ANTHROPIC_API_KEY", "SOME_API_KEY", "CLAUDECODE", *KEY_NAMES)
    for name in (*others, CLAUDE_KEY):
        monkeypatch.setenv(name, "secret-from-the-parent")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/somewhere")
    for_claude, for_bridge = claude_cli.environment(), bridge_env(KEY, "sonnet", Path("claude"), "w")
    assert not {*others, CLAUDE_KEY} & set(for_claude) and not set(others) & set(for_bridge)
    assert for_bridge[CLAUDE_KEY] == KEY
    assert for_claude["CLAUDE_CONFIG_DIR"] == for_bridge["CLAUDE_CONFIG_DIR"] == "/somewhere"
    assert for_claude["CLAUDE_CODE_DISABLE_ATTACHMENTS"] == "1"  # 「@ファイル名」で、PC のファイルを読ませない


def test_only_the_gateway_reaches_the_bridge_and_never_from_docker():
    assert [role for role in OUTBOUND if role != "launcher" and "claude_bridge" in outbound(role, Mode.NATIVE)] == ["llm_gateway"]
    assert not [role for role in OUTBOUND if role != "launcher" and "claude_bridge" in outbound(role, Mode.DOCKER)]
    assert allowed_endpoints("claude_bridge", Mode.NATIVE) == frozenset()
    with pytest.raises(ForbiddenTargetError):
        LockedClient("llm_gateway", "claude_bridge", mode=Mode.DOCKER)


def test_the_bridge_is_closed_without_its_key():
    class NeverAsked:
        def __getattr__(self, name):
            raise AssertionError(f"鍵が無いのに {name} が呼ばれた")

    async def main():
        transport = httpx.ASGITransport(create_app(KEY, NeverAsked()))
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8708") as client:
            for headers in ({}, {KEY_HEADER: "x" * 43}):
                assert (await client.get("/status", headers=headers)).status_code == 403
                asked = await client.post("/ask", headers=headers, json={"system": "s", "user": "u", "schema": {}})
                assert asked.status_code == 403
    asyncio.run(main())


# 監視は解除できないので、別プロセスで試す。許可する実行ファイルの役は Python 自身
PROBE = r'''
import json, os, socket, subprocess, sys
from pathlib import Path
from arena.shared import process_guard, topology

work, python = Path(sys.argv[1]), sys.executable
other = os.environ.get("COMSPEC", "/bin/sh")
stranger = socket.create_server(("127.0.0.1", 0))
process_guard.arm("claude_bridge", topology.Mode.NATIVE, None, Path(python))
PIPES = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")

def attempt(action):
    try:
        return action() or "ok"
    except Exception as exc:
        return type(exc).__name__

def talk():
    process = subprocess.Popen([python, "-c", "print(input())"], executable=python, cwd=work, **PIPES)
    return process.communicate("hello", timeout=30)[0].strip()

print(json.dumps({
    "allowed": attempt(talk),
    "other_program": attempt(lambda: subprocess.Popen([other], executable=other, **PIPES).kill()),
    "disguised": attempt(lambda: subprocess.Popen([python, "-c", ""], executable=other, **PIPES).kill()),
    "shell": attempt(lambda: subprocess.Popen("exit 0", shell=True, **PIPES).kill()),
    "os_system": attempt(lambda: os.system("exit 0")),
    "write": attempt(lambda: (work / "x.txt").write_text("changed")),
    "delete": attempt(lambda: os.remove(work / "keep.txt")),
    "connect": attempt(lambda: socket.create_connection(stranger.getsockname(), 2).close()),
    "dns": attempt(lambda: socket.getaddrinfo("example.com", 443)),
}))
'''


def test_the_bridge_process_can_only_start_the_given_program(tmp_path):
    (tmp_path / "keep.txt").write_text("original")
    env = {**bridge_env(KEY, "sonnet", None, str(tmp_path)), "PYTHONPATH": str(ROOT)}
    done = subprocess.run([sys.executable, "-c", PROBE, str(tmp_path)], capture_output=True, text=True, cwd=ROOT, env=env,
                          timeout=60, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)
    assert result.pop("allowed") == "hello"
    assert {result.pop("connect"), result.pop("dns")} == {"ForbiddenTargetError"}
    assert set(result.values()) == {"ForbiddenOperationError"}, result
    assert (tmp_path / "keep.txt").read_text() == "original" and not (tmp_path / "x.txt").exists()


def test_the_bridge_starts_through_the_guarded_runner_with_one_program():
    text = (ROOT / "arena/launcher/claude_bridge.py").read_text(encoding="utf-8")
    assert "run_services(" in text and "runnable=program" in text and "uvicorn" not in text
    granted = [p.name for p in (ROOT / "arena").rglob("*.py") if "runnable=" in p.read_text(encoding="utf-8")]
    assert granted == ["claude_bridge.py"]
