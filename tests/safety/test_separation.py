"""権限の分離。各サービスのコードと鍵が、必要な範囲に収まっていること。"""

import ast
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from arena.attacker import catalog
from arena.attacker.planner import make_plan
from arena.launcher.native import child_env
from arena.referee.app import StartRequest
from arena.referee.match import MatchConfig
from arena.shared.accounts import USERS
from arena.shared.auth import KEY_NAMES, KEYS_BY_ROLE
from arena.shared.limits import ABSOLUTE_MAX_ROUNDS, DEFAULT_ROUNDS
from arena.shared.messages import AttackAction, PlanRequest
from arena.shared.sender import send_all
from tests.helpers import FakeLLM

ROOT = Path(__file__).resolve().parents[2]
SERVICES = ("target", "waf", "attacker", "defender", "referee", "llm_gateway", "ui_proxy")


def imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names |= {node.module} | {f"{node.module}.{a.name}" for a in node.names}
    return names


@pytest.mark.parametrize("service", [*SERVICES, "shared"])
def test_services_only_import_themselves_and_shared(service):
    """別のサービスのコードに依存しない。コンテナに自分の分だけを入れられる条件でもある。"""
    for path in (ROOT / "arena" / service).glob("*.py"):
        for name in imports(path):
            if name.startswith("arena."):
                assert name.split(".")[1] in (service, "shared"), f"{path.name} が {name} を読み込んでいる"


@pytest.mark.parametrize("service", ["attacker", "defender"])
def test_agents_do_not_know_the_mock_site_accounts(service):
    for path in (ROOT / "arena" / service).glob("*.py"):
        assert not any("accounts" in name for name in imports(path)), path
    assert not set(catalog.PASSWORDS) & set(USERS.values())


def test_only_the_locked_client_opens_connections():
    """通信を始める手段が、宛先を固定したクライアント以外に無いこと。"""
    risky = re.compile(r"httpx\.(AsyncClient|Client|get|post|stream|request)\(|urllib\.request|import requests|aiohttp"
                       r"|create_connection|open_connection|http\.client|ftplib|smtplib|paramiko")
    found = {p.relative_to(ROOT).as_posix() for p in (ROOT / "arena").rglob("*.py") if risky.search(p.read_text(encoding="utf-8"))}
    assert found == {"arena/shared/locked_client.py"}


def test_no_service_can_run_generated_code():
    risky = {"eval", "exec", "compile", "__import__"}
    for path in (ROOT / "arena").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in risky, path
        if path.parent.name != "launcher":
            assert not {"subprocess", "pickle", "importlib"} & imports(path), path


def test_each_process_receives_only_its_own_keys(monkeypatch):
    monkeypatch.setenv("SOME_API_KEY", "secret-from-the-parent")
    keys = {name: name.lower() * 3 for name in KEY_NAMES}
    for role in SERVICES:
        env = child_env(role, keys, {"LLM_PROVIDER": "ollama"})
        assert {k for k in env if k in KEY_NAMES} == set(KEYS_BY_ROLE[role])
        assert "SOME_API_KEY" not in env
        assert ("LLM_PROVIDER" in env) == (role == "llm_gateway")
    assert KEYS_BY_ROLE["defender"] == ("DEFENDER_API_TOKEN",)
    assert not {"BENIGN_TOKEN", "WAF_ADMIN_TOKEN", "TARGET_TOKEN"} & set(KEYS_BY_ROLE["attacker"])


# --- LLM の出力と上限 ---

VALID = {"scenario": "sqli_search", "encoding": "plain", "requests": 10, "source": "own_ips", "ip_spread": 1, "client": "browser"}


@pytest.mark.parametrize("change", [
    {"scenario": "real_malware"}, {"requests": 100_000}, {"requests": -1}, {"ip_spread": 99}, {"encoding": "shellcode"},
    {"url": "http://example.com/"}, {"host": "example.com"}, {"payload": "自由な文字列"}, {"source": "8.8.8.8"},
])
def test_out_of_menu_llm_answers_are_discarded(change):
    import asyncio

    answer = {"reason": "x", "actions": [{**VALID, **change}]}
    planned = asyncio.run(make_plan(PlanRequest(round=1), [], FakeLLM(answer)))
    assert planned.source == "fallback" and "範囲外" in planned.note
    with pytest.raises(ValidationError):
        AttackAction(**{**VALID, **change})


def test_payloads_never_point_to_another_host():
    for payload in catalog.SQLI + catalog.XSS + catalog.TRAVERSAL + catalog.ADMIN_PAGES + catalog.BURST_WORDS:
        assert not re.search(r"https?:|//[a-z0-9-]+\.|\.(com|net|org|jp|io)\b|\d+\.\d+\.\d+\.\d+", payload, re.I), payload


@pytest.mark.parametrize("rounds", [0, -1, ABSOLUTE_MAX_ROUNDS + 1, 10**9])
def test_round_limit_cannot_be_exceeded(rounds):
    assert (DEFAULT_ROUNDS, ABSOLUTE_MAX_ROUNDS) == (10, 30)
    for model in (MatchConfig, StartRequest):
        with pytest.raises(ValidationError):
            model(rounds=rounds)
    assert MatchConfig().rounds == StartRequest().rounds == DEFAULT_ROUNDS


def test_sender_refuses_more_than_the_round_budget():
    import asyncio

    with pytest.raises(ValueError, match="上限"):
        asyncio.run(send_all(None, [None] * 61, 60))
