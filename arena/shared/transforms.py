"""検査の前に掛ける変換。WAF と防衛側が同じ処理を使う。"""

import html
from collections.abc import Collection
from urllib.parse import unquote

# ルールに書かれた順番によらず、この順に掛ける
TRANSFORMS = (("url_decode", unquote), ("html_unescape", html.unescape), ("lowercase", str.lower))


def apply_transforms(value: str, names: Collection[str]) -> str:
    for name, convert in TRANSFORMS:
        if name in names:
            value = convert(value)
    return value
