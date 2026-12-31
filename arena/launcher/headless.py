"""画面なしで 1 試合を行い、経過を文字で表示する。"""

import json

import httpx

from arena.shared.locked_client import LockedClient
from arena.shared.topology import Mode

_SOURCE = {"llm": "LLM", "fallback": "代替"}


def _show(event: dict) -> None:
    kind, d = event["type"], event["data"]
    match kind:
        case "match_started":
            llm = d["llm"]
            state = f"{llm['label']} / {llm['model']}" if llm["ready"] else f"使わない（{llm['detail']}）"
            print(f"試合開始 {d['match_id']}  LLM: {state}", flush=True)
        case "attack_planned":
            actions = "、".join(f"{a['title']}×{a['requests']}({a['encoding']})" for a in d["actions"])
            print(f"第{d['round']}ラウンド 攻撃[{_SOURCE[d['source']]}] {actions}" + (f"  ※{d['note']}" if d["note"] else ""), flush=True)
        case "overblock":
            print(f"  !! 過剰遮断: 正常 {d['benign_total']} 件中 {d['benign_blocked']} 件を遮断。"
                  f"{d['score']:.0f} 点に確定し、{'、'.join(d['revoked'])} を取り消し", flush=True)
        case "round_finished":
            print(f"  検知率 {d['detection']:.0%}（{d['attack_blocked']}/{d['attack_total']}）"
                  f"  誤検知率 {d['false_positive']:.1%}（{d['benign_blocked']}/{d['benign_total']}）  得点 {d['score']}", flush=True)
        case "defense_planned":
            texts = {r["id"]: r["text"] for r in d["ruleset"]["rules"]}
            print(f"  防衛[{_SOURCE[d['source']]}] {d['analysis']}" + (f"  ※{d['note']}" if d["note"] else ""), flush=True)
            for rule_id in d["added"]:
                print(f"    + {rule_id}: {texts[rule_id]}", flush=True)
            if d["removed"]:
                print(f"    - 取り下げ: {'、'.join(d['removed'])}", flush=True)
            for item in d["rejected"]:
                print(f"    × 不採用: {item['why']}", flush=True)


async def play(settings: dict) -> dict:
    """試合を始め、最後の出来事（match_finished）の中身を返す。"""
    async with LockedClient("launcher", "ui", timeout=30, mode=Mode.NATIVE) as client:
        response = await client.request("POST", "/api/match", json=settings)
        if response.status_code != 200:
            raise RuntimeError(f"試合を始められません: {response.text}")
        timeout = httpx.Timeout(10, read=60)
        async with client.stream("GET", "/api/events", timeout=timeout) as stream:
            async for line in stream.aiter_lines():
                if not line.startswith("data: "):
                    continue
                event = json.loads(line[6:])
                _show(event)
                if event["type"] == "match_finished":
                    return event["data"]
    raise RuntimeError("試合の途中で、審判との接続が切れました")
