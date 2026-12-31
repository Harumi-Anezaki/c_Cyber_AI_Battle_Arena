"""サービスどうしの鍵の確認。各プロセスには、必要な鍵だけが環境変数で渡される。"""

import hmac
import os
import secrets

from fastapi import Header, HTTPException

KEY_HEADER = "X-Arena-Key"

KEY_NAMES = (
    "ATTACK_TOKEN",         # 攻撃側 → WAF。この鍵の通信は「攻撃」として記録される
    "BENIGN_TOKEN",         # 審判 → WAF。この鍵の通信は「正常」として記録される
    "WAF_ADMIN_TOKEN",      # 審判 → WAF の管理
    "TARGET_TOKEN",         # WAF → 標的
    "ATTACKER_API_TOKEN",   # 審判 → 攻撃側
    "DEFENDER_API_TOKEN",   # 審判 → 防衛側
    "UI_API_TOKEN",         # 画面 → 審判
)

# llm_gateway → Claude Code の窓口。窓口は Docker なし版にしか無いので、.env で配る KEY_NAMES とは分ける
CLAUDE_KEY = "CLAUDE_BRIDGE_TOKEN"

# プロセスごとに渡す鍵
KEYS_BY_ROLE = {
    "target": ("TARGET_TOKEN",),
    "waf": ("ATTACK_TOKEN", "BENIGN_TOKEN", "WAF_ADMIN_TOKEN", "TARGET_TOKEN"),
    "attacker": ("ATTACK_TOKEN", "ATTACKER_API_TOKEN"),
    "defender": ("DEFENDER_API_TOKEN",),
    "referee": ("BENIGN_TOKEN", "WAF_ADMIN_TOKEN", "ATTACKER_API_TOKEN", "DEFENDER_API_TOKEN", "UI_API_TOKEN"),
    "llm_gateway": (),
    "ui_proxy": ("UI_API_TOKEN",),
}


def new_key() -> str:
    return secrets.token_urlsafe(32)


def load_key(name: str) -> str:
    value = os.environ.get(name, "")
    if len(value) < 32:
        raise RuntimeError(f"{name} がありません。scripts/arena.py から起動してください")
    return value


def matches(given: str | None, expected: str) -> bool:
    return hmac.compare_digest((given or "").encode(), expected.encode())


def key_checker(expected: str):
    """FastAPI の依存関係として使う。鍵が違えば 403 を返す。"""

    def check(x_arena_key: str = Header(default="")) -> None:
        if not matches(x_arena_key, expected):
            raise HTTPException(status_code=403, detail="鍵が違います")

    return check
