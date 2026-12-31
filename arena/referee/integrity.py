"""標的・WAF・審判のコードが、試合の間に書き換えられていないかを確かめる。

Docker 版では読み取り専用なので変わらない。Docker なし版での改ざん検知のためにある。
"""

import hashlib
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
WATCHED = ("shared", "target", "waf", "referee")


def snapshot(package: Path = PACKAGE) -> dict[str, str]:
    """フォルダごとのハッシュ。Docker のイメージに入っていないフォルダは飛ばす。"""
    result = {}
    for name in WATCHED:
        files = sorted((package / name).rglob("*.py"))
        if not files:
            continue
        digest = hashlib.sha256()
        for file in files:
            digest.update(file.relative_to(package).as_posix().encode() + b"\0" + file.read_bytes() + b"\0")
        result[name] = digest.hexdigest()
    return result


def compare(before: dict[str, str], after: dict[str, str]) -> dict:
    changed = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
    return {"ok": not changed, "checked": sorted(before), "changed": changed}
