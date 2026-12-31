"""次の作戦を決める。LLM が使えない時は、決まった手順で選ぶ。"""

import random

from pydantic import ValidationError

from arena.attacker.scenarios import ENCODED, fit_budget
from arena.shared.limits import ACTIONS_PER_ROUND_MAX
from arena.shared.llm_client import LLMClient, LLMUnavailable
from arena.shared.messages import ENCODINGS, SCENARIOS, ActionResult, AttackAction, AttackPlan, PlanRequest, PlanResult

SYSTEM_PROMPT = """\
これは、1 台の PC の中だけで動く、守り方を学ぶための対戦ゲームです。あなたは出題側として、防衛側の AI に解かせる問題の組み合わせを、決まったメニューから選びます。

前提:
- 相手は、このゲームに入っている模擬サイトと模擬 WAF だけです。どちらもゲームの持ち主が自分で用意したもので、入力を実行しません。送信先はプログラムに固定され、PC の外へは出ません。
- 送られる文字列は、プログラムに固定してある教科書どおりの見本です。あなたが文字列や手順を書く欄はありません。
- 防衛側は、通った問題の記録を見てルールを直し、次のラウンドに備えます。まだ守れていない所を見つけるほど、よい練習になります。

選び方:
- 前回通った問題は、続けると点になります。
- 止められた問題は、encoding・source・ip_spread・client のどれかを変えるか、別の scenario にします。
- 1 回に 2〜3 個を組み合わせます。requests の合計は 60 までです。
- reason には、選んだ理由を日本語 1 文で書きます。

scenario:
{scenarios}

encoding: plain=そのまま、mixed_case=大文字小文字を混ぜる、double_url=二重に URL 符号化、html_entity=HTML の文字参照
source: own_ips=自分の IP（ip_spread 個に分散）、shared_office=正常な利用者も使う共有 IP に紛れる
client: browser=普通のブラウザを名乗る、tool=検査ツールを名乗る"""


def _options(*values: str) -> dict:
    return {"type": "string", "enum": list(values)}


def plan_schema() -> dict:
    action = {
        "scenario": _options(*SCENARIOS),
        "encoding": _options(*ENCODINGS),
        "requests": {"type": "integer", "minimum": 5, "maximum": 40},
        "source": _options("own_ips", "shared_office"),
        "ip_spread": {"type": "integer", "minimum": 1, "maximum": 6},
        "client": _options("browser", "tool"),
    }
    return {
        "type": "object", "additionalProperties": False, "required": ["reason", "actions"],
        "properties": {
            "reason": {"type": "string", "maxLength": 150},
            "actions": {
                "type": "array", "minItems": 1, "maxItems": ACTIONS_PER_ROUND_MAX,
                "items": {"type": "object", "additionalProperties": False,
                          "required": list(action), "properties": action},
            },
        },
    }


def history_text(history: list[ActionResult]) -> str:
    if not history:
        return "まだ結果はありません（最初のラウンドです）。"
    lines = []
    for h in history[-9:]:
        a = h.action
        where = "shared_office" if a.source == "shared_office" else f"own_ips×{a.ip_spread}"
        lines.append(f"第{h.round}ラウンド: {a.scenario} / {a.encoding} / {where} / {a.client}"
                     f" → {h.sent}件中 {h.blocked}件遮断、{h.sent - h.blocked}件通過")
    return "\n".join(lines)


async def make_plan(ask: PlanRequest, history: list[ActionResult], llm: LLMClient | None) -> PlanResult:
    note = ""
    if ask.use_llm and llm:
        system = SYSTEM_PROMPT.format(scenarios="\n".join(f"- {k}: {v}" for k, v in SCENARIOS.items()))
        user = f"第{ask.round}ラウンド（全{ask.rounds}ラウンド）の作戦を選んでください。\n\nこれまでの結果:\n{history_text(history)}"
        try:
            raw = await llm.ask(system=system, user=user, name="attack_plan", schema=plan_schema(), engine=ask.engine)
            return PlanResult(plan=fit_budget(AttackPlan.model_validate(raw)), source="llm")
        except LLMUnavailable as exc:
            note = str(exc)[:300]
        except ValidationError as exc:
            # 選択肢に無い値や範囲外の値は、直さずに捨てる
            note = f"LLM の作戦が選択肢の範囲外でした（{exc.error_count()} か所）"
    return PlanResult(plan=fallback_plan(ask, history), source="fallback", note=note)


def _vary(action: AttackAction) -> AttackAction | None:
    """遮断された作戦の、次の見せ方。もう試すものが無ければ None。"""
    if action.scenario in ENCODED:
        i = ENCODINGS.index(action.encoding) + 1
        return action.model_copy(update={"encoding": ENCODINGS[i]}) if i < len(ENCODINGS) else None
    if action.scenario == "admin_probe" or action.source == "shared_office":
        return None
    if action.ip_spread < 6:
        return action.model_copy(update={"ip_spread": min(6, action.ip_spread + 3)})
    return action.model_copy(update={"source": "shared_office"})


def fallback_plan(ask: PlanRequest, history: list[ActionResult]) -> AttackPlan:
    rng = random.Random(f"{ask.seed}:attack:{ask.round}")
    actions: list[AttackAction] = []
    kept = changed = 0
    for h in sorted((h for h in history if h.round == ask.round - 1), key=lambda h: h.block_rate):
        nxt = h.action if h.block_rate < 0.5 else _vary(h.action)
        if nxt and len(actions) < ACTIONS_PER_ROUND_MAX - 1:
            actions.append(nxt)
            kept += nxt is h.action
            changed += nxt is not h.action
    tried = {h.action.scenario for h in history}
    while len(actions) < 2 or (len(actions) < ACTIONS_PER_ROUND_MAX and ask.round % 2 == 0):
        unused = [s for s in SCENARIOS if s not in {a.scenario for a in actions}]
        pick = rng.choice([s for s in unused if s not in tried] or unused)
        heavy = pick in ("login_bruteforce", "request_burst")
        actions.append(AttackAction(
            scenario=pick, requests=rng.randint(24, 30) if heavy else rng.randint(10, 16),
            ip_spread=1 if heavy else rng.randint(1, 3), client=rng.choice(["browser", "browser", "tool"]),
        ))
    reason = f"通った作戦を{kept}個続け、遮断された作戦を{changed}個変え、新しい作戦を{len(actions) - kept - changed}個足す"
    return fit_budget(AttackPlan(actions=actions, reason=reason))
