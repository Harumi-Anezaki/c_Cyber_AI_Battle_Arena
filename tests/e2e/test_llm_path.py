"""LLM の代役を立て、LLM を使う経路を最初から最後まで確かめる。"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from arena.launcher.native import NativeArena, busy_ports
from arena.shared.topology import LLM_PORTS, LOOPBACK
from tests.e2e.answers import ANSWERS
from tests.e2e.playing import played


class FakeLMStudio(BaseHTTPRequestHandler):
    def _reply(self, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        self._reply({"data": [{"id": "google/gemma-4-e4b"}]})

    def do_POST(self) -> None:
        ask = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        answer = json.dumps(ANSWERS[ask["response_format"]["json_schema"]["name"]], ensure_ascii=False)
        self._reply({"choices": [{"message": {"content": answer}, "finish_reason": "stop"}]})

    def log_message(self, *_: object) -> None:
        pass


class _Server(ThreadingHTTPServer):
    allow_reuse_address = False  # Windows では、動いている LM Studio とポートを取り合ってしまうため


@pytest.fixture
def lm_studio():
    try:
        server = _Server((LOOPBACK, LLM_PORTS["lmstudio"]), FakeLMStudio)
    except OSError:
        pytest.skip("LM Studio のポートが使われているため、代わりのサーバーを立てられない")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield
    server.shutdown()
    server.server_close()


def check_llm_match(report: dict) -> None:
    assert [p["source"] for p in report["attack_plans"]] == ["llm", "llm"]
    assert [(r["id"], r["source"]) for r in report["rules"]] == [("R1", "llm")]  # 使えない案は採用されない
    first, second = report["rounds"]
    assert (first["detection"], second["detection"], second["false_positive"]) == (0.0, 1.0, 0.0)


def test_llm_answers_drive_both_sides(lm_studio):
    with NativeArena(), played(rounds=2, use_llm=True) as (report, _):
        assert report["llm"]["ready"] and report["llm"]["model"] == "google/gemma-4-e4b"
        check_llm_match(report)


def test_claude_code_answers_drive_both_sides():
    """Claude Code の部分だけを代役にし、窓口・中継・両エージェント・審判は本物を通す。"""
    with NativeArena(claude_model="haiku", modules={"claude_bridge": "tests.e2e.stub_claude"}):
        with played(rounds=2, use_llm=True, engine="claude") as (report, folder):
            assert (report["llm"]["ready"], report["llm"]["label"], report["llm"]["model"]) == (True, "Claude Code", "haiku")
            assert "Claude Code / haiku" in (folder / "report.md").read_text(encoding="utf-8")
            check_llm_match(report)
    assert busy_ports() == []
