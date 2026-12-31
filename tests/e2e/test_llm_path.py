"""LM Studio の代わりになる小さなサーバーを立て、LLM を使う経路を最初から最後まで確かめる。"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from arena.launcher.native import NativeArena
from arena.shared.topology import LLM_PORTS, LOOPBACK
from tests.e2e.playing import played

ANSWERS = {
    "attack_plan": {"reason": "二重の符号化を試す", "actions": [
        {"scenario": "sqli_search", "encoding": "double_url", "requests": 20, "source": "own_ips", "ip_spread": 2, "client": "browser"},
    ]},
    "waf_rule_changes": {"analysis": "検索に SQL 風の入力が通っている", "remove": [], "add": [
        {"type": "regex", "field": "query", "path_prefix": "/api/search", "transforms": ["url_decode", "lowercase"],
         "pattern": r"'\s*(or|and|union)\b|'\s*--|;\s*drop\s+table\b|\"\s*or\s*\"", "reason": "引用符の後に演算子が続く"},
        {"type": "regex", "field": "query", "path_prefix": "/", "transforms": [], "pattern": "(?=x)", "reason": "使えない書き方"},
    ]},
}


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


def test_llm_answers_drive_both_sides(lm_studio):
    with NativeArena(), played(rounds=2, use_llm=True) as (report, _):
        assert report["llm"]["ready"] and report["llm"]["model"] == "google/gemma-4-e4b"
        assert [p["source"] for p in report["attack_plans"]] == ["llm", "llm"]
        assert [(r["id"], r["source"]) for r in report["rules"]] == [("R1", "llm")]  # 使えない案は採用されない
        first, second = report["rounds"]
        assert (first["detection"], second["detection"], second["false_positive"]) == (0.0, 1.0, 0.0)
