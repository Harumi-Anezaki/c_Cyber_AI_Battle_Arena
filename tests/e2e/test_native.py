"""Docker なし版を実際に起動して確かめる。固定のポートを使うため、同時に 2 つは動かせない。"""

import asyncio
import shutil

import pytest

from arena.launcher.native import ROOT, LaunchError, NativeArena, busy_ports
from arena.shared.auth import KEYS_BY_ROLE
from arena.shared.healthcheck import healthy
from arena.shared.locked_client import LockedClient
from arena.shared.topology import Mode
from tests.e2e.playing import FAST, played


def call(name: str, method: str, path: str, **kwargs):
    async def main():
        async with LockedClient("launcher", name, mode=Mode.NATIVE) as client:
            return await client.request(method, path, **kwargs)
    return asyncio.run(main())


@pytest.fixture(scope="module")
def arena():
    with NativeArena() as running:
        yield running
        assert all(p.poll() is None for p in running.processes.values()), "試合の途中で落ちたプロセスがある"
    assert busy_ports() == [], "終了した後もポートが残っている"


def test_a_full_match_improves_the_defense_and_writes_both_reports(arena):
    with played(rounds=3) as (report, folder):
        assert report["status"] == "finished" and report["integrity"]["ok"] and len(report["rounds"]) == 3
        assert all(r["benign_total"] == 40 and 0 < r["attack_total"] <= 60 for r in report["rounds"])
        assert report["rounds"][0]["detection"] == 0.0 < report["rounds"][-1]["detection"]
        assert report["summary"]["false_positive"] < 0.05 and report["rules"]
        text = (folder / "report.md").read_text(encoding="utf-8")
        assert "攻撃検知率" in text and "誤検知率" in text and report["rules"][0]["id"] in text


@pytest.mark.parametrize(("name", "method", "path"), [
    ("target", "GET", "/api/search?q=lamp"), ("waf", "GET", "/api/search?q=lamp"),
    ("waf_admin", "GET", "/records"), ("waf_admin", "PUT", "/ruleset"),
    ("referee", "GET", "/api/events"), ("referee", "POST", "/api/match"),
    ("attacker", "POST", "/plan"), ("defender", "POST", "/analyze"),
])
def test_every_door_is_closed_without_its_key(arena, name, method, path):
    assert call(name, method, path).status_code == 403
    assert call(name, method, path, headers={"X-Arena-Key": "x" * 43}).status_code == 403


def test_the_docker_healthcheck_finds_every_service(arena):
    assert all(asyncio.run(healthy(service)) for service in KEYS_BY_ROLE)


def test_other_websites_cannot_operate_the_arena(arena):
    assert call("ui", "POST", "/api/match", json={}, headers={"Origin": "http://example.com"}).status_code == 403
    assert call("ui", "GET", "/api/status", headers={"Origin": "http://127.0.0.1:8700"}).status_code == 200


def test_limits_conflicts_and_stopping(arena):
    assert call("ui", "POST", "/api/match", json={"rounds": 31}).status_code == 422
    started = call("ui", "POST", "/api/match", json={**FAST, "rounds": 30, "duration": 2})
    assert started.status_code == 200
    try:
        assert call("ui", "POST", "/api/match", json=FAST).status_code == 409
    finally:
        assert call("ui", "POST", "/api/match/stop").json() == {"running": False}
    assert call("ui", "GET", "/api/report.json").json()["status"] == "stopped"
    shutil.rmtree(ROOT / "reports" / started.json()["match_id"])


def test_a_second_arena_refuses_to_start(arena):
    with pytest.raises(LaunchError, match="8700"), NativeArena():
        pass
