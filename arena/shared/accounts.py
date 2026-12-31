"""模擬サイトの架空の利用者。サイトの中だけで通じる値で、秘密情報ではない。

使うのは標的と審判（正常な通信）だけ。攻撃側と防衛側は読み込まない（テストで確かめる）。
"""

USERS = {"alice": "maple-42", "bob": "river-77", "carol": "stone-15", "admin": "orchid-93"}
SHOPPERS = ("alice", "bob", "carol")
SESSION_PREFIX = "sess_"
ADMIN_TOKEN = "adm_" + "7f3a9c21e5b80d46"


def session_of(user: str) -> str:
    return SESSION_PREFIX + user
