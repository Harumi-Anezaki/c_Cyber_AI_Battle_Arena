"""正常な利用者の通信。攻撃に似た文字や動きを、わざと混ぜてある。

人数と件数は毎ラウンド同じで、中身と時刻だけが seed で変わる。
"""

import random
from collections.abc import Callable

from arena.shared.accounts import ADMIN_TOKEN, SHOPPERS, USERS, session_of
from arena.shared.limits import BENIGN_PER_ROUND
from arena.shared.people import BROWSERS, HOME_IPS, OFFICE_IP
from arena.shared.sender import PlannedRequest

NORMAL_WORDS = (
    "lamp", "mug", "scarf", "garden hose", "desk lamp", "travel mug", "wool scarf", "poster", "ladder", "cotton shirt",
)
TRICKY_WORDS = (
    "O'Brien", "union jack flag", "select comfort mattress", "drop leaf table", "table; chairs",
    "5' ladder -- aluminium", "heart <3 necklace", "script font", "rock & roll", "100% cotton",
    "black or white scarf", "\"desk lamp\"", "vintage... poster",
)
NICKNAMES = ("D'Angelo", "<3 Mika", "Rock & Roll", "Anna; Ben", "Union Jack", "O'Neil", "Hana")
ADMIN_PAGES = ("/admin/config", "/admin/users", "/admin/backup")

Step = dict[str, object]


def _search(words: tuple[str, ...]) -> Callable[[random.Random, str], Step]:
    return lambda rng, user: {"method": "GET", "path": "/api/search", "params": {"q": rng.choice(words)}}


def _login(rng: random.Random, user: str) -> Step:
    return {"method": "POST", "path": "/api/login", "json": {"username": user, "password": USERS[user]}}


def _mistyped_login(rng: random.Random, user: str) -> Step:
    return {"method": "POST", "path": "/api/login", "json": {"username": user, "password": USERS[user][:-1]}}


def _read_settings(rng: random.Random, user: str) -> Step:
    section = rng.choice(("profile", "display", "notice"))
    return {"method": "GET", "path": "/api/settings", "params": {"section": section}, "session": session_of(user)}


def _rename(rng: random.Random, user: str) -> Step:
    return {"method": "POST", "path": "/api/settings", "json": {"nickname": rng.choice(NICKNAMES)}, "session": session_of(user)}


def _admin(rng: random.Random, user: str) -> Step:
    return {"method": "GET", "path": rng.choice(ADMIN_PAGES), "admin_token": ADMIN_TOKEN}


_normal, _tricky = _search(NORMAL_WORDS), _search(TRICKY_WORDS)
SHOPPER = (_normal, _normal, _tricky)
MEMBER = (_login, _read_settings)
FORGETFUL = (_mistyped_login, _mistyped_login, _login)  # 2 回打ち間違えてから入る
PROFILE = (_login, _read_settings, _rename)
ADMINISTRATOR = (_admin, _admin)
OFFICE = (_normal, _normal, _tricky, _normal, _mistyped_login, _login, _normal, _normal)  # 共有 IP の 8 人分

CAST = (SHOPPER,) * 4 + (MEMBER,) * 3 + (FORGETFUL,) * 2 + (PROFILE,) * 2 + (ADMINISTRATOR, OFFICE)
assert sum(map(len, CAST)) == BENIGN_PER_ROUND


def build_benign(round_no: int, seed: int, duration: float) -> list[PlannedRequest]:
    rng = random.Random(f"{seed}:benign:{round_no}")
    homes = rng.sample(HOME_IPS, len(CAST) - 1)
    requests = []
    for steps in CAST:
        ip = OFFICE_IP if steps is OFFICE else homes.pop()
        agent, user = rng.choice(BROWSERS), rng.choice(SHOPPERS)
        times = sorted(rng.uniform(0, duration) for _ in steps)
        for at, step in zip(times, steps, strict=True):
            requests.append(PlannedRequest(at=round(at, 3), client_ip=ip, user_agent=agent, **step(rng, user)))
    return sorted(requests, key=lambda r: r.at)
