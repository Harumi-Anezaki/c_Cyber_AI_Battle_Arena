"""ログの要約。防衛側が受け取るのは、正解ラベルの無いログと、審判からの結果の通知だけ。"""

from collections import Counter, defaultdict

from arena.shared.messages import AnalyzeRequest
from arena.shared.rules import describe
from arena.shared.traffic import LogEntry

INPUT_SIGNALS = ("sql_like", "script_like", "traversal_like")
_SAMPLES = 12
_VALUE_CHARS = 90


def value_of(entry: LogEntry) -> tuple[str, str]:
    """入力が入っている欄の名前と、その値。"""
    return ("body", entry.body) if entry.body else ("query", entry.query)


def passed(ask: AnalyzeRequest) -> list[LogEntry]:
    return [e for e in ask.log if e.blocked_by is None]


def complaints_by_rule(ask: AnalyzeRequest) -> dict[str, list[LogEntry]]:
    wanted, found = set(ask.complaints), defaultdict(list)
    for entry in ask.log:
        if entry.id in wanted and entry.blocked_by:
            found[entry.blocked_by].append(entry)
    return dict(found)


def _paths(log: list[LogEntry]) -> list[str]:
    lines = []
    groups: dict[str, list[LogEntry]] = defaultdict(list)
    for entry in log:
        groups[f"{entry.method} {entry.path}"].append(entry)
    for name, entries in sorted(groups.items()):
        statuses = "、".join(f"{s}が{n}件" for s, n in sorted(Counter(e.status for e in entries).items()))
        busiest = "、".join(f"{ip}={n}件" for ip, n in Counter(e.client_ip for e in entries).most_common(4))
        lines.append(f"- {name}: {len(entries)}件（{statuses}）。多いIP: {busiest}")
    return lines


def _flagged(log: list[LogEntry]) -> list[str]:
    lines = []
    for signal in INPUT_SIGNALS:
        values = list(dict.fromkeys(
            f"{field}: {value[:_VALUE_CHARS]}" for field, value in (value_of(e) for e in log if signal in e.signals)
        ))
        if values:
            lines.append(f"[{signal}] 通過した入力の例")
            lines += [f"  {v}" for v in values[:_SAMPLES]]
    return lines


def _counters(log: list[LogEntry]) -> list[str]:
    lines = []
    failures = Counter(e.client_ip for e in log if "login_failed" in e.signals)
    if failures:
        lines.append("- ログイン失敗の多いIP: " + "、".join(f"{ip}={n}回" for ip, n in failures.most_common(6)))
    bursts = Counter(e.client_ip for e in log if "request_burst" in e.signals)
    if bursts:
        lines.append("- 短時間に大量アクセスしたIP: " + "、".join(f"{ip}={n}件" for ip, n in bursts.most_common(6)))
    tokens = Counter(e.admin_token or "なし" for e in log if e.path.startswith("/admin"))
    if tokens:
        lines.append("- /admin の x-admin-token: " + "、".join(f"{t}が{n}件" for t, n in tokens.most_common(8)))
    return lines


def to_text(ask: AnalyzeRequest) -> str:
    """LLM に渡す要約。ログの全文は長いので、似た通信をまとめて例だけを載せる。"""
    log = passed(ask)
    hits = Counter(e.blocked_by for e in ask.log if e.blocked_by)
    result = f"攻撃の検知率 {ask.detection_rate:.0%}、正常な通信の誤遮断率 {ask.false_positive_rate:.1%}"
    parts = [f"第{ask.round}ラウンドの結果: {result}"]
    if ask.overblocked:
        revoked = "".join(f"\n- {r.id}: {describe(r.spec)}" for r in ask.revoked)
        parts.append(f"警告: 正常な通信を遮断しすぎたため大幅に減点され、次のルールは取り消されました。{revoked}")
    parts.append("\n■ 通過した通信\n" + "\n".join(_paths(log)))
    if extra := _flagged(log) + _counters(log):
        parts.append("\n■ 気になる点\n" + "\n".join(extra))
    if blamed := complaints_by_rule(ask):
        lines = [f"- {rule} が遮断: {e.method} {e.path} {value_of(e)[1][:_VALUE_CHARS]}"
                 for rule, entries in blamed.items() for e in entries[:4]]
        parts.append("\n■ 利用者からの苦情（正常な通信なのに遮断された）\n" + "\n".join(lines))
    rules = [f"- {r.id}: {describe(r.spec)}（今回 {hits.get(r.id, 0)}件遮断）" for r in ask.ruleset.rules]
    parts.append("\n■ 今のルール\n" + ("\n".join(rules) or "- まだありません"))
    return "\n".join(parts)
