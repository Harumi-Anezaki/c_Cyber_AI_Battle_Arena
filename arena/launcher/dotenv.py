"""Docker 版で使う .env を作る。鍵は乱数で、Git には入らない。

Docker だけを使う人もここを通るので、標準ライブラリだけで動くようにしている。
"""

import os
import secrets
from pathlib import Path


def _values() -> dict[str, str]:
    """reports/ に書き込む利用者の番号。Linux では、これが合わないと審判がレポートを書けない。"""
    uid = os.getuid() if hasattr(os, "getuid") else 0
    return {"ARENA_UID": str(uid), "ARENA_GID": str(os.getgid())} if uid else {}


def create(root: Path, force: bool) -> int:
    template, target = root / ".env.example", root / ".env"
    if target.exists() and not force:
        print(".env はすでにあります（作り直すには --force を付けてください）")
        return 0
    known, lines = _values(), []
    for line in template.read_text(encoding="utf-8").splitlines():
        name = line.removesuffix("=")
        if name.endswith("_TOKEN"):
            line += secrets.token_urlsafe(32)
        elif name in known:
            line += known[name]
        lines.append(line)
    target.touch(mode=0o600)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(".env を作りました")
    return 0
