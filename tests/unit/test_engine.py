import time

import pytest

from arena.shared.rules import RuleSet
from arena.waf.engine import Engine, Inspected, under
from tests.helpers import rule


def item(path="/api/search", query="", body="", ip="203.0.113.10", **headers) -> Inspected:
    return Inspected(client_ip=ip, path=path, query=query, body=body, headers={k.replace("_", "-"): v for k, v in headers.items()})


def engine(*rules) -> Engine:
    e = Engine()
    e.load(RuleSet(version=1, rules=list(rules)))
    return e


@pytest.mark.parametrize(("transforms", "query", "hit"), [
    ([], "q=' or 1=1", True),
    ([], "q=' OR 1=1", False),
    (["lowercase"], "q=' oR 1=1", True),
    (["lowercase"], "q=%27%20OR 1=1", False),
    (["lowercase", "url_decode"], "q=%27%20OR 1=1", True),
    (["html_unescape", "lowercase"], "q=&#x27; OR 1=1", True),
])
def test_regex_transforms(transforms, query, hit):
    e = engine(rule("R1", type="regex", field="query", pattern=r"'\s*or\b", transforms=transforms))
    assert (e.evaluate(item(query=query), 0) == "R1") is hit


def test_path_prefix_matches_whole_segments():
    assert under("/admin/users", "/admin") and under("/admin", "/admin/") and under("/x", "/")
    assert not under("/administrator", "/admin")


def test_rate_limit_counts_per_ip_and_window():
    e = engine(rule("R1", type="rate_limit", path_prefix="/api/search", max_requests=3, window_sec=10))
    assert [e.evaluate(item(), t) for t in (0, 1, 2, 3)] == [None, None, None, "R1"]
    assert e.evaluate(item(ip="198.51.100.11"), 3) is None
    assert e.evaluate(item(path="/api/login"), 3) is None
    assert e.evaluate(item(), 10.5) is None  # 最初の 1 回が窓から外れた


def test_failures_only_rate_limit_ignores_successful_requests():
    e = engine(rule("R1", type="rate_limit", path_prefix="/api/login", max_requests=2, window_sec=30, count="failures"))
    login = item(path="/api/login")
    assert all(e.evaluate(login, t) is None for t in range(5))
    e.note_failure(login, 5)
    e.note_failure(login, 6)
    assert e.evaluate(login, 7) == "R1"


def test_counters_reset_between_rounds_and_survive_rule_changes():
    limit = rule("R1", type="rate_limit", path_prefix="/", max_requests=1, window_sec=60)
    e = engine(limit)
    e.evaluate(item(), 0)
    e.load(RuleSet(version=2, rules=[limit, rule("R2", type="ip_block", cidr="192.0.2.0/24")]))
    assert e.evaluate(item(), 1) == "R1"
    e.reset_counters()
    assert e.evaluate(item(), 2) is None


@pytest.mark.parametrize(("condition", "pattern", "token", "hit"), [
    ("missing", "", "", True), ("missing", "", "x", False),
    ("not_match", "^adm_", "guest", True), ("not_match", "^adm_", "", True), ("not_match", "^adm_", "adm_1", False),
    ("match", "guest", "guest", True), ("match", "guest", "adm_1", False),
])
def test_header_check(condition, pattern, token, hit):
    e = engine(rule("R1", type="header_check", header="x-admin-token", condition=condition, pattern=pattern, path_prefix="/admin"))
    assert (e.evaluate(item(path="/admin/users", x_admin_token=token), 0) == "R1") is hit
    assert e.evaluate(item(path="/api/search"), 0) is None


def test_ip_block():
    e = engine(rule("R1", type="ip_block", cidr="203.0.113.0/24"))
    assert e.evaluate(item(), 0) == "R1" and e.evaluate(item(ip="198.51.100.11"), 0) is None


def test_hostile_regex_cannot_freeze_the_waf():
    """標準の re なら終わらない式と入力でも、すぐに判定が終わる。"""
    e = engine(rule("R1", type="regex", field="query", pattern=r"(a+)+$"))
    started = time.perf_counter()
    for _ in range(100):
        e.evaluate(item(query="a" * 5000 + "!"), 0)
    assert time.perf_counter() - started < 1.0
