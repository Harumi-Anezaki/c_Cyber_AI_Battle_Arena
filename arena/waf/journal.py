"""通信の記録帳。正解ラベルを含むため、読めるのは管理用の鍵を持つ審判だけ。"""

import asyncio
from collections import deque

from arena.shared.traffic import TrafficRecord

KEEP = 5000


class Journal:
    def __init__(self) -> None:
        self._records: deque[TrafficRecord] = deque(maxlen=KEEP)
        self._seq = 0
        self._arrived = asyncio.Event()

    def next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def add(self, record: TrafficRecord) -> None:
        self._records.append(record)
        self._arrived.set()

    def after(self, seq: int) -> list[TrafficRecord]:
        return [r for r in self._records if r.seq > seq]

    async def wait_after(self, seq: int, timeout: float) -> list[TrafficRecord]:
        """seq より後の記録を返す。まだ無ければ、届くまで timeout 秒だけ待つ。"""
        if found := self.after(seq):
            return found
        self._arrived.clear()
        try:
            await asyncio.wait_for(self._arrived.wait(), timeout)
        except TimeoutError:
            return []
        return self.after(seq)

    def clear(self) -> None:
        self._records.clear()
        self._seq = 0
