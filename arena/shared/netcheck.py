"""Docker 版の確認用。外部への経路（デフォルトルート）が無いことを調べる。

経路表を読むだけで、外部へのパケットは送らない。
使い方: docker compose exec defender python -m arena.shared.netcheck
"""

import sys
from pathlib import Path


def default_routes(table: str) -> list[str]:
    rows = [line.split() for line in table.splitlines()[1:] if line.strip()]
    return [row[0] for row in rows if len(row) > 7 and row[1] == "00000000" and row[7] == "00000000"]


def main() -> int:
    path = Path("/proc/net/route")
    if not path.exists():
        print("この確認は、Docker のコンテナの中で実行してください")
        return 2
    found = default_routes(path.read_text(encoding="ascii"))
    print(f"NG: 外部への経路があります: {found}" if found else "OK: 外部への経路はありません")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
