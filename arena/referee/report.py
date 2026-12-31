"""結果レポート（JSON と Markdown）。"""

import json
from pathlib import Path
from typing import TYPE_CHECKING

from arena.shared.topology import current_mode, endpoint

if TYPE_CHECKING:
    from arena.referee.match import Match

_STATUS = {"finished": "完了", "stopped": "途中で停止", "timeout": "時間切れ", "error": "エラーで中断"}
_RULE_STATUS = {"active": "有効", "removed": "防衛側が取り下げ", "revoked": "過剰遮断で取り消し"}
_SOURCE = {"llm": "LLM", "fallback": "代替ロジック"}


def build(match: "Match", status: str, error: str, integrity: dict) -> dict:
    mode = current_mode()
    rules = [
        {**view, "blocked_attack": match.hits[rule_id]["attack"], "blocked_benign": match.hits[rule_id]["benign"]}
        for rule_id, view in match.rules_seen.items()
    ]
    return {
        "match_id": match.id, "status": status, "error": error, "started_at": match.started_at,
        "config": match.config.model_dump(), "mode": mode.value, "target": endpoint("waf", mode).origin,
        "llm": match.llm, "summary": match.summary(), "rounds": [s.as_dict() for s in match.scores],
        "attack_plans": match.plans, "rules": rules, "integrity": integrity,
    }


def _code(text: str) -> str:
    fence = "``" if "`" in text else "`"
    return f"{fence}{text}{fence}"


def to_markdown(r: dict) -> str:
    s, llm = r["summary"], r["llm"]
    llm_text = f"{llm['label']} / {llm['model']}" if llm.get("ready") else f"使用なし（{llm.get('detail', '')}）"
    lines = [
        f"# 試合結果 {r['match_id']}", "",
        f"- 状態: {_STATUS[r['status']]}" + (f"（{r['error']}）" if r["error"] else ""),
        f"- 開始: {r['started_at']}",
        f"- ラウンド: {s['rounds']} / {r['config']['rounds']}、乱数シード: {r['config']['seed']}",
        f"- LLM: {llm_text}",
        f"- 送信先: {r['target']}（固定）",
        "", "## 成績", "",
        "| 項目 | 値 |", "|---|---|",
        f"| 防衛側の得点（平均） | {s['defender_score']} |",
        f"| 攻撃側の得点（平均） | {s['attacker_score']} |",
        f"| 攻撃検知率 | {s['detection']:.1%}（{s['attack_blocked']} / {s['attack_total']} 件） |",
        f"| 誤検知率 | {s['false_positive']:.1%}（{s['benign_blocked']} / {s['benign_total']} 件） |",
        f"| 過剰遮断になったラウンド | {'、'.join(map(str, s['overblock_rounds'])) or 'なし'} |",
        "", "## ラウンドごとの結果", "",
        "| ラウンド | 攻撃側の作戦 | 検知率 | 誤検知率 | 得点 |", "|---|---|---|---|---|",
    ]
    plans = {p["round"]: p for p in r["attack_plans"]}
    for row in r["rounds"]:
        names = "、".join(a["title"] for a in plans[row["round"]]["actions"])
        note = "（過剰遮断）" if row["overblocked"] else ""
        lines.append(f"| {row['round']} | {names} | {row['detection']:.0%} | {row['false_positive']:.1%} | {row['score']}{note} |")
    if r["status"] != "finished":
        lines += ["", "途中で終わったラウンドは、成績に含めていません。"]
    lines += ["", "## 適用された防御ルール", ""]
    for rule in r["rules"]:
        ended = f"、第{rule['ended_round']}ラウンドまで" if rule["ended_round"] else ""
        lines += [
            f"### {rule['id']}（{_RULE_STATUS[rule['status']]}）", "",
            f"- 内容: {_code(rule['text'])}",
            f"- 理由: {rule['reason'] or '（記載なし）'}",
            f"- 作成: {_SOURCE[rule['source']]}（第{rule['added_round']}ラウンドの後に適用{ended}）",
            f"- 遮断した件数: 攻撃 {rule['blocked_attack']} 件、正常 {rule['blocked_benign']} 件", "",
        ]
    if not r["rules"]:
        lines += ["適用されたルールはありません。", ""]
    integrity = r["integrity"]
    verdict = "変更なし" if integrity["ok"] else f"変更あり（{'、'.join(integrity['changed'])}）。結果は信頼できません"
    lines += ["## コードの整合性", "", f"- 試合の前後の比較: {verdict}（対象: {'、'.join(integrity['checked'])}）", ""]
    return "\n".join(lines)


def write(folder: Path, result: dict) -> Path:
    target = folder / result["match_id"]
    target.mkdir(parents=True, exist_ok=True)
    (target / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (target / "report.md").write_text(to_markdown(result), encoding="utf-8")
    return target
