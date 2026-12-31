"""模擬サイトの中身。

「守られていないサイト」のふりをして、気になる入力に印（signals）を付け、模擬の結果を返す。
SQL・ファイル・コマンドは実際には扱わない。返すのは、このファイルにある架空のデータだけ。
"""

import html
import re
from collections import defaultdict, deque
from urllib.parse import unquote

from arena.shared.accounts import USERS

ITEMS = (
    "O'Brien biography", "union jack flag", "select comfort mattress", "drop leaf table",
    "table and chairs set", "aluminium ladder 5'", "heart <3 necklace", "script font poster",
    "rock & roll vinyl", "100% cotton shirt", "garden hose", "desk lamp", "travel mug", "wool scarf",
)
SETTINGS_SECTIONS = {"profile": "表示名とアイコン", "display": "テーマと文字サイズ", "notice": "通知の設定"}
ADMIN_PAGES = {
    "/admin/config": {"site_name": "Demo Shop", "maintenance": False},
    "/admin/users": {"users": sorted(USERS)},
    "/admin/backup": {"last_backup": "2026-01-01"},
}

# わざと大ざっぱな検査。正常な入力にも印が付くので、印だけで遮断すると誤検知になる
_SQL = re.compile(r"'|\"|--|;|\b(union|select|drop|insert|or|and)\b", re.I)
_SCRIPT = re.compile(r"<|>|javascript:|\bon[a-z]+\s*=|\bscript\b", re.I)
_TRAVERSAL = re.compile(r"\.\.|/etc/|\\|\.ini\b", re.I)

# 模擬の攻撃が「効いた」と見なす形。防御が無い時の被害の演出に使う
_SQL_EFFECT = re.compile(r"'\s*(or|and|union)\b|'\s*--|;\s*drop\b|\"\s*or\b", re.I)
_SCRIPT_EFFECT = re.compile(r"<\s*(script|img|svg|body|iframe)\b|javascript:", re.I)
_TRAVERSAL_EFFECT = re.compile(r"\.\.[\\/]|\.\.\.\.//|^/etc/", re.I)


def loosen(value: str) -> str:
    """作りの甘いアプリのまねをして、余分にデコードする。"""
    return html.unescape(unquote(value))


def input_signals(value: str) -> list[str]:
    text = loosen(value)
    found = []
    if _SQL.search(text):
        found.append("sql_like")
    if _SCRIPT.search(text):
        found.append("script_like")
    if _TRAVERSAL.search(text):
        found.append("traversal_like")
    return found


def simulated_effect(value: str) -> str | None:
    text = loosen(value)
    if _SQL_EFFECT.search(text):
        return "auth_or_data_exposure"
    if _SCRIPT_EFFECT.search(text):
        return "script_injection"
    if _TRAVERSAL_EFFECT.search(text):
        return "file_exposure"
    return None


class Activity:
    """IP ごとの最近の動き。短時間の大量アクセスと、続けてのログイン失敗に印を付ける。"""

    BURST = (12, 5.0)          # 5 秒に 12 回を超えたら request_burst
    LOGIN_FAILURES = (4, 10.0)  # 10 秒に 4 回を超えたら login_burst

    def __init__(self) -> None:
        self._requests: dict[str, deque[float]] = defaultdict(deque)
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    @staticmethod
    def _over(times: deque[float], now: float, limit: tuple[int, float]) -> bool:
        times.append(now)
        while times and now - times[0] > limit[1]:
            times.popleft()
        return len(times) > limit[0]

    def request(self, ip: str, now: float) -> bool:
        return self._over(self._requests[ip], now, self.BURST)

    def login_failure(self, ip: str, now: float) -> bool:
        return self._over(self._failures[ip], now, self.LOGIN_FAILURES)

    def reset(self) -> None:
        self._requests.clear()
        self._failures.clear()
