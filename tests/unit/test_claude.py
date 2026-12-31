"""Claude Code を呼ぶ部分。本物は呼ばず、Python を Claude Code の代わりに動かして確かめる。"""

import asyncio
import json
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException

from arena.launcher import claude_cli
from arena.launcher.claude_cli import ClaudeCli, ClaudeError, read_answer
from arena.llm_gateway.app import Completion, create_app
from arena.llm_gateway.claude import ClaudeCode, build_claude
from arena.shared.auth import CLAUDE_KEY
from arena.shared.locked_client import LockedClient

ECHO = "import json,sys; print(json.dumps({'structured_output': {'said': sys.stdin.buffer.read().decode('utf-8')}}))"
SLEEP = "import time; time.sleep(60)"


def result(**changes) -> str:
    return json.dumps({"is_error": False, "result": "", **changes})


# --- 答えの読み取り ---

def test_the_structured_answer_is_used():
    assert read_answer(result(structured_output={"a": 1}, result='{"a": 2}'), "") == {"a": 1}


@pytest.mark.parametrize(("stdout", "stderr", "message"), [
    (result(is_error=True, result="Not logged in · Please run /login"), "", "ログインしていません"),
    (result(is_error=True, result="You've hit your session limit · resets 3pm"), "", "session limit · resets 3pm"),
    (result(is_error=True, result=None, subtype="error_max_turns"), "", "error_max_turns"),
    (result(result="お手伝いできません"), "", "決まった形で答えませんでした: お手伝いできません"),
    ("", "error: unknown option '--safe-mode'", "新しくしてください"),
    ("", "", "出力がありません"),
])
def test_every_failure_is_explained(stdout, stderr, message):
    with pytest.raises(ClaudeError, match=message):
        read_answer(stdout, stderr)


# --- 実行ファイルを探す ---

def test_the_newest_bundled_program_is_used_only_when_nothing_is_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(claude_cli.shutil, "which", lambda name: None)
    assert claude_cli.find() is None

    def put(path: str) -> Path:
        file = tmp_path / path / claude_cli._EXE
        file.parent.mkdir(parents=True)
        file.touch()
        return file.resolve()

    put(".vscode/extensions/anthropic.claude-code-2.1.99-x64/resources/native-binary")
    newest = put(".some-editor/extensions/anthropic.claude-code-2.1.358-x64/resources/native-binary")
    assert claude_cli.find() == newest
    installed = put(".local/bin")
    assert claude_cli.find() == installed
    on_path = put("on-path")
    monkeypatch.setattr(claude_cli.shutil, "which", lambda name: str(on_path))
    assert claude_cli.find() == on_path


@pytest.mark.skipif(sys.platform != "win32", reason="Windows の npm だけの事情")
def test_the_npm_command_file_is_replaced_by_the_real_program(tmp_path, monkeypatch):
    (tmp_path / "claude.cmd").touch()
    real = tmp_path / "node_modules/@anthropic-ai/claude-code/bin/claude.exe"
    real.parent.mkdir(parents=True)
    real.touch()
    monkeypatch.setattr(claude_cli.shutil, "which", lambda name: str(tmp_path / "claude.cmd"))
    assert claude_cli.find() == real.resolve()


# --- 呼び出し ---

@pytest.fixture
def cli(tmp_path, monkeypatch):
    """command の代わりに、指示文に入れた Python のコードを動かす。"""
    monkeypatch.setattr(claude_cli, "command", lambda program, model, system, schema: [str(program), "-c", system])
    yield (made := ClaudeCli(Path(sys.executable), "sonnet", tmp_path))
    made.stop()


def test_the_question_goes_in_and_the_answer_comes_out(cli):
    assert cli.ask(ECHO, "第1ラウンド", {}) == {"said": "第1ラウンド"}


def test_a_slow_answer_is_given_up(cli, monkeypatch):
    monkeypatch.setattr(claude_cli, "LLM_TIMEOUT_SEC", 0.5)
    with pytest.raises(ClaudeError, match="0.5 秒以内"):
        cli.ask(SLEEP, "", {})
    assert cli._running.poll() is not None


def test_a_question_left_by_a_stopped_match_is_cancelled_by_the_next_one(cli):
    left: list[str] = []

    def ask_and_wait():
        try:
            cli.ask(SLEEP, "", {})
        except ClaudeError as exc:
            left.append(str(exc))

    thread = threading.Thread(target=ask_and_wait)
    thread.start()
    while cli._running is None:
        time.sleep(0.01)
    assert cli.ask(ECHO, "次の試合", {}) == {"said": "次の試合"}
    thread.join(10)
    assert not thread.is_alive() and "動かせませんでした" in left[0]


def test_a_missing_program_is_explained(tmp_path):
    gone = ClaudeCli(tmp_path / "claude", "sonnet", tmp_path)
    assert "起動できません" in gone.problem()
    with pytest.raises(ClaudeError, match="起動し直してください"):
        gone.ask("s", "u", {})


def test_the_login_is_checked_once_in_a_while(cli, monkeypatch):
    codes = iter([1, 0, 9])
    start = cli._start
    monkeypatch.setattr(cli, "_start", lambda args: start([sys.executable, "-c", f"raise SystemExit({next(codes)})"]))
    assert "/login" in cli.problem() and "/login" in cli.problem()  # 2 回目は覚えていた結果
    cli._login = (cli._login[0] - claude_cli._LOGIN_NG_SEC, cli._login[1])
    assert cli.problem() == "" == cli.problem()
    cli._login = (cli._login[0] - claude_cli._LOGIN_OK_SEC, "")
    assert "確かめられません" in cli.problem()


# --- 中継 ---

ASK = {"system": "s", "user": "u", "schema_name": "attack_plan", "schema": {"type": "object"}}


def claude(handler) -> ClaudeCode:
    return ClaudeCode("sonnet", LockedClient("llm_gateway", "claude_bridge", transport=httpx.MockTransport(handler)))


def test_the_gateway_passes_the_question_on_and_returns_the_answer_as_text():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={"answer": {"理由": "x"}})

    answer = asyncio.run(claude(handler).complete(Completion(**ASK, engine="claude")))
    assert json.loads(answer["content"]) == {"理由": "x"}
    assert seen == [("http://127.0.0.1:8708/ask", {"system": "s", "user": "u", "schema": {"type": "object"}})]


@pytest.mark.parametrize(("handler", "code", "message"), [
    (lambda r: httpx.Response(502, json={"detail": "利用枠を使い切りました"}), 502, "利用枠"),
    (lambda r: httpx.Response(500, text="oops"), 503, "窓口"),
])
def test_problems_at_the_bridge_become_errors(handler, code, message):
    with pytest.raises(HTTPException, match=message) as caught:
        asyncio.run(claude(handler).complete(Completion(**ASK, engine="claude")))
    assert caught.value.status_code == code


def test_claude_is_only_available_where_the_launcher_prepared_it(monkeypatch):
    monkeypatch.delenv(CLAUDE_KEY, raising=False)
    status = asyncio.run(build_claude().status())
    assert not status["ready"] and "見つかりません" in status["detail"]
    with pytest.raises(HTTPException, match="見つかりません"):
        asyncio.run(build_claude().complete(Completion(**ASK, engine="claude")))
    monkeypatch.setenv(CLAUDE_KEY, "k" * 43)
    assert build_claude().client is not None
    monkeypatch.setenv("ARENA_MODE", "docker")
    assert "Docker なし版だけ" in asyncio.run(build_claude().status())["detail"]


def test_each_question_goes_to_the_chosen_engine_and_other_sites_are_refused():
    class Named:
        def __init__(self, name):
            self.name = name

        async def status(self):
            return {"label": self.name}

        async def complete(self, ask):
            return {"content": self.name}

    async def main():
        app = create_app({"local": Named("LM Studio"), "claude": Named("Claude Code")})
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://127.0.0.1:8707") as client:
            assert (await client.get("/status")).json() == {"local": {"label": "LM Studio"}, "claude": {"label": "Claude Code"}}
            assert (await client.post("/complete", json=ASK)).json()["content"] == "LM Studio"
            assert (await client.post("/complete", json={**ASK, "engine": "claude"})).json()["content"] == "Claude Code"
            assert (await client.post("/complete", json={**ASK, "engine": "https://example.com"})).status_code == 422
            for headers in ({"Host": "example.com:8707"}, {"Origin": "https://example.com"}):
                assert (await client.post("/complete", json={**ASK, "engine": "claude"}, headers=headers)).status_code == 403
    asyncio.run(main())
