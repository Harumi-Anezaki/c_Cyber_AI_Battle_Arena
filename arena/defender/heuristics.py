"""LLM が使えない時の、決まった手順でのルール作り。ログに現れた兆候だけを手がかりにする。"""

from collections import Counter

from arena.defender.digest import complaints_by_rule, passed, value_of
from arena.shared.limits import MAX_CHANGES_PER_ROUND
from arena.shared.messages import AnalyzeRequest
from arena.shared.rules import Proposal, RateLimitRule, RegexRule, RuleSet, compile_pattern
from arena.shared.traffic import LogEntry
from arena.shared.transforms import apply_transforms

SIGNATURES = {
    "sql_like": r"'\s*(or|and|union)\b|'\s*--|;\s*drop\s+table\b|\"\s*or\s*\\?\"|\bunion\s+select\b",
    "script_like": r"<\s*(script|img|svg|body|iframe)\b|javascript:",
    "traversal_like": r"\.\.[\\/]|\.{4}//|[=\"]\s*/etc/",
}
# 弱い順。見つかった入力に当たる、いちばん弱い変換を選ぶ
_STEPS = (["lowercase"], ["url_decode", "lowercase"], ["url_decode", "html_unescape", "lowercase"])
_NAMES = {"sql_like": "SQL風", "script_like": "スクリプト風", "traversal_like": "パス横断風"}


def _regex_rules(ask: AnalyzeRequest, log: list[LogEntry], add: list[dict], remove: list[str]) -> None:
    for signal, pattern in SIGNATURES.items():
        regex = compile_pattern(pattern)
        for field in ("query", "body"):
            values = [v for f, v in (value_of(e) for e in log if signal in e.signals) if f == field]
            scores = [sum(regex.search(apply_transforms(v, steps)) is not None for v in values) for steps in _STEPS]
            if not values or max(scores) == 0:
                continue
            steps = _STEPS[scores.index(max(scores))]
            same = [r for r in ask.ruleset.rules
                    if isinstance(r.spec, RegexRule) and r.spec.pattern == pattern and r.spec.field == field]
            # 前からある変換を落とすと、塞いだはずの見せ方が復活してしまう
            steps = [s for s in _STEPS[-1] if s in steps or any(s in r.spec.transforms for r in same)]
            if any(set(steps) == set(r.spec.transforms) for r in same):
                continue
            remove += [r.id for r in same]
            add.append({"type": "regex", "field": field, "pattern": pattern, "transforms": steps,
                        "reason": f"{_NAMES[signal]}の入力が {max(scores)} 件通過した"})


def _limit(ask: AnalyzeRequest, path: str, count: str, maximum: int, window: int, reason: str,
           add: list[dict], remove: list[str]) -> None:
    if any(a["type"] == "rate_limit" and (a["path_prefix"], a["count"]) == (path, count) for a in add):
        return  # 苦情を受けて緩めたばかりのルールは、同じ回に締め直さない
    same = [r for r in ask.ruleset.rules
            if isinstance(r.spec, RateLimitRule) and r.spec.path_prefix == path and r.spec.count == count]
    if any(r.spec.max_requests <= maximum for r in same):
        return
    remove += [r.id for r in same]
    add.append({"type": "rate_limit", "path_prefix": path, "max_requests": maximum, "window_sec": window,
                "count": count, "reason": reason})


def _rate_rules(ask: AnalyzeRequest, log: list[LogEntry], add: list[dict], remove: list[str]) -> None:
    failures = Counter(e.client_ip for e in log if "login_failed" in e.signals)
    if failures and (max(failures.values()) >= 5 or sum(failures.values()) >= 14):
        # 1 つの IP に集中していなければ、分散した総当たりと見て厳しくする
        maximum = 4 if max(failures.values()) >= 5 else 3
        _limit(ask, "/api/login", "failures", maximum, 30, f"ログインの失敗が {sum(failures.values())} 回続いた", add, remove)

    noisy = {e.client_ip for e in log if "request_burst" in e.signals}
    if noisy:
        quiet = Counter(e.client_ip for e in log if e.path == "/api/search" and e.client_ip not in noisy)
        maximum = max(8, max(quiet.values(), default=0) + 2)
        _limit(ask, "/api/search", "all", maximum, 10, f"{len(noisy)} 個のIPから短時間に大量のアクセスがあった", add, remove)


def _admin_rule(ask: AnalyzeRequest, log: list[LogEntry], add: list[dict]) -> None:
    admin = [e for e in log if e.path.startswith("/admin")]
    bad = [e for e in admin if {"admin_without_token", "admin_bad_token"} & set(e.signals)]
    if not bad:
        return
    # 印の付かなかった利用者のトークンは、先頭の文字がそろっている
    prefixes = {e.admin_token[:4] for e in admin if e.admin_token and e not in bad}
    check = {"condition": "missing"}
    if len(prefixes) == 1 and (prefix := prefixes.pop()).replace("_", "").isalnum():
        check = {"condition": "not_match", "pattern": f"^{prefix}"}
    add.append({"type": "header_check", "path_prefix": "/admin", "header": "x-admin-token", **check,
                "reason": f"正しいトークンの無い管理ページへのアクセスが {len(bad)} 件通過した"})


def _soften(ask: AnalyzeRequest, add: list[dict], remove: list[str]) -> None:
    """苦情の出たルールを緩める。回数の制限は広げ、それ以外は外す。"""
    rules = {r.id: r for r in ask.ruleset.rules}
    for rule_id, entries in complaints_by_rule(ask).items():
        rule = rules.get(rule_id)
        # 共有 IP では、回数の制限に正常な利用者が 1 件巻き込まれることは避けにくい。2 件から緩める
        if rule is None or (isinstance(rule.spec, RateLimitRule) and len(entries) < 2):
            continue
        remove.append(rule_id)
        if isinstance(rule.spec, RateLimitRule):
            spec = rule.spec.model_dump()
            spec["max_requests"] = min(200, spec["max_requests"] * 3 // 2 + 1)
            spec["reason"] = f"正常な通信を {len(entries)} 件遮断したため、回数を広げた"
            add.append(spec)


def propose(ask: AnalyzeRequest, note: str = "") -> Proposal:
    log = passed(ask)
    add: list[dict] = []
    remove: list[str] = []
    _soften(ask, add, remove)
    kept = ask.model_copy(update={
        "ruleset": RuleSet(version=ask.ruleset.version, rules=[r for r in ask.ruleset.rules if r.id not in remove]),
    })
    _regex_rules(kept, log, add, remove)
    _rate_rules(kept, log, add, remove)
    _admin_rule(kept, log, add)
    add = add[:MAX_CHANGES_PER_ROUND]
    if add:
        analysis = "ログから見つけたこと: " + " / ".join(a["reason"] for a in add)
    else:
        analysis = "新しい兆候は見つからなかった。今のルールを続ける。"
    return Proposal(analysis=analysis[:600], add=add, remove=list(dict.fromkeys(remove)), source="fallback", note=note)
