"""ルールの評価。上から順に調べ、最初に当たったルールで遮断する。"""

import ipaddress
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass

from arena.shared.limits import MAX_INSPECT_CHARS
from arena.shared.rules import HeaderRule, IpBlockRule, RateLimitRule, RegexRule, Rule, RuleSet, compile_pattern
from arena.shared.transforms import apply_transforms


@dataclass(frozen=True)
class Inspected:
    """検査の対象にする値。query と body は、アプリが受け取る形（1 回デコード済み）。"""

    client_ip: str
    path: str
    query: str
    body: str
    headers: dict[str, str]


def under(path: str, prefix: str) -> bool:
    """path が prefix の下にあるか。/admin は /admin/x に当たり、/administrator には当たらない。"""
    base = prefix.rstrip("/")
    return not base or path == base or path.startswith(base + "/")


class _Counter:
    """IP ごとに、窓の中の回数を数える。"""

    def __init__(self, limit: int, window: float):
        self.limit, self.window = limit, window
        self._times: dict[str, deque[float]] = defaultdict(deque)

    def full(self, ip: str, now: float) -> bool:
        times = self._times[ip]
        while times and now - times[0] >= self.window:
            times.popleft()
        return len(times) >= self.limit

    def add(self, ip: str, now: float) -> None:
        self._times[ip].append(now)

    def clear(self) -> None:
        self._times.clear()


class Engine:
    def __init__(self) -> None:
        self.ruleset = RuleSet()
        self._checks: list[tuple[Rule, Callable[[Inspected, float], bool]]] = []
        self._counters: dict[str, _Counter] = {}

    def load(self, ruleset: RuleSet) -> None:
        """ルールを入れ替える。残ったルールの回数は引き継ぐ。"""
        old, self._counters = self._counters, {}
        checks = []
        for rule in ruleset.rules:
            if isinstance(rule.spec, RateLimitRule):
                kept = old.get(rule.id)
                self._counters[rule.id] = kept or _Counter(rule.spec.max_requests, rule.spec.window_sec)
            checks.append((rule, self._build(rule)))
        self._checks, self.ruleset = checks, ruleset

    def reset_counters(self) -> None:
        for counter in self._counters.values():
            counter.clear()

    def _build(self, rule: Rule) -> Callable[[Inspected, float], bool]:
        match rule.spec:
            case RegexRule() as spec:
                regex = compile_pattern(spec.pattern)

                def check_regex(item: Inspected, now: float) -> bool:
                    if not under(item.path, spec.path_prefix):
                        return False
                    value = item.headers.get("user-agent", "") if spec.field == "user_agent" else getattr(item, spec.field)
                    return regex.search(apply_transforms(value[:MAX_INSPECT_CHARS], spec.transforms)) is not None

                return check_regex
            case RateLimitRule() as spec:
                counter = self._counters[rule.id]
                return lambda item, now: under(item.path, spec.path_prefix) and counter.full(item.client_ip, now)
            case IpBlockRule() as spec:
                network = ipaddress.IPv4Network(spec.cidr)
                return lambda item, now: ipaddress.ip_address(item.client_ip) in network
            case HeaderRule() as spec:
                regex = compile_pattern(spec.pattern) if spec.condition != "missing" else None

                def check_header(item: Inspected, now: float) -> bool:
                    if not under(item.path, spec.path_prefix):
                        return False
                    value = item.headers.get(spec.header, "")[:MAX_INSPECT_CHARS]
                    if regex is None:
                        return not value
                    return (regex.search(value) is not None) == (spec.condition == "match")

                return check_header
        raise TypeError(f"知らないルールです: {rule.spec!r}")

    def evaluate(self, item: Inspected, now: float) -> str | None:
        """遮断するなら、当たったルールの番号を返す。"""
        for rule, check in self._checks:
            if check(item, now):
                return rule.id
        for rule, _ in self._checks:
            spec = rule.spec
            if isinstance(spec, RateLimitRule) and spec.count == "all" and under(item.path, spec.path_prefix):
                self._counters[rule.id].add(item.client_ip, now)
        return None

    def note_failure(self, item: Inspected, now: float) -> None:
        """標的が 4xx を返した通信を、「失敗だけを数える」ルールに反映する。"""
        for rule, _ in self._checks:
            spec = rule.spec
            if isinstance(spec, RateLimitRule) and spec.count == "failures" and under(item.path, spec.path_prefix):
                self._counters[rule.id].add(item.client_ip, now)
