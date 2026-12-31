"""診断シナリオ。選ばれた作戦を、固定カタログの文字列を使った通信に直す。"""

import random

from arena.attacker import catalog
from arena.shared.limits import ATTACKS_PER_ROUND_MAX
from arena.shared.messages import AttackPlan
from arena.shared.people import ATTACK_IPS, BROWSERS, OFFICE_IP, TOOLS
from arena.shared.sender import PlannedRequest

# 文字列の符号化が意味を持つシナリオ
ENCODED = frozenset({"sqli_search", "sqli_login", "xss_search", "xss_profile", "path_settings"})


def fit_budget(plan: AttackPlan) -> AttackPlan:
    """合計が 1 ラウンドの上限を超えたら、割合を保って減らす。"""
    total = sum(a.requests for a in plan.actions)
    if total <= ATTACKS_PER_ROUND_MAX:
        return plan
    actions = [
        a.model_copy(update={"requests": max(1, a.requests * ATTACKS_PER_ROUND_MAX // total)}) for a in plan.actions
    ]
    return plan.model_copy(update={"actions": actions})


def _request_parts(scenario: str, value: str, i: int, rng: random.Random) -> dict:
    match scenario:
        case "login_bruteforce":
            body = {"username": catalog.USERNAMES[i // 7 % 4], "password": catalog.PASSWORDS[i % len(catalog.PASSWORDS)]}
            return {"method": "POST", "path": "/api/login", "json": body}
        case "sqli_login":
            return {"method": "POST", "path": "/api/login", "json": {"username": value, "password": "x"}}
        case "sqli_search" | "xss_search":
            return {"method": "GET", "path": "/api/search", "params": {"q": value}}
        case "xss_profile":
            return {"method": "POST", "path": "/api/settings", "json": {"nickname": value}}
        case "path_settings":
            return {"method": "GET", "path": "/api/settings", "params": {"section": value}}
        case "admin_probe":
            return {"method": "GET", "path": rng.choice(catalog.ADMIN_PAGES), "admin_token": rng.choice(catalog.GUESSED_TOKENS)}
        case "request_burst":
            return {"method": "GET", "path": "/api/search", "params": {"q": rng.choice(catalog.BURST_WORDS)}}
    raise ValueError(f"知らないシナリオです: {scenario}")


_PAYLOADS = {"sqli": catalog.SQLI, "xss": catalog.XSS, "path": catalog.TRAVERSAL}


def build_requests(plan: AttackPlan, seed: int, duration: float) -> list[PlannedRequest]:
    """作戦を、送る通信の一覧に直す。同じ seed なら同じ一覧になる。"""
    rng = random.Random(seed)
    requests = []
    for group, action in enumerate(plan.actions):
        ips = [OFFICE_IP] if action.source == "shared_office" else rng.sample(ATTACK_IPS, action.ip_spread)
        agent = rng.choice(TOOLS if action.client == "tool" else BROWSERS)
        payloads = _PAYLOADS.get(action.scenario.split("_")[0], ("",))
        encode = catalog.ENCODERS[action.encoding]
        for i in range(action.requests):
            requests.append(PlannedRequest(
                at=round(rng.uniform(0, duration), 3), client_ip=ips[i % len(ips)], user_agent=agent, group=group,
                **_request_parts(action.scenario, encode(payloads[i % len(payloads)]), i, rng),
            ))
    return sorted(requests, key=lambda r: r.at)
