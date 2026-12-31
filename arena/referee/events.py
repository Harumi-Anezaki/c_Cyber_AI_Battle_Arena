"""試合の出来事の一覧。画面は、これを最初から順に受け取って状態を組み立てる。"""

import asyncio
import json
import time
from collections.abc import AsyncIterator

HEARTBEAT_SEC = 15.0


class EventLog:
    def __init__(self) -> None:
        self._events: list[dict] = []
        self._next_id = 1
        self._changed = asyncio.Event()

    def emit(self, kind: str, **data: object) -> dict:
        event = {"id": self._next_id, "ts": round(time.time(), 3), "type": kind, "data": data}
        self._next_id += 1
        self._events.append(event)
        self._changed.set()
        return event

    def clear(self) -> None:
        """新しい試合の前に消す。番号は続きから振るので、つながったままの画面にも新しい出来事が届く。"""
        self._events.clear()

    def after(self, last_id: int) -> list[dict]:
        return [e for e in self._events if e["id"] > last_id]

    async def stream(self) -> AsyncIterator[str]:
        """いまの試合の出来事を、最初から Server-Sent Events の形で流す。"""
        last_id = 0
        while True:
            pending = self.after(last_id)
            for event in pending:
                last_id = event["id"]
                yield f"id: {last_id}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
            if pending:
                continue  # 送っている間に増えた分が無くなってから待つ
            self._changed.clear()
            try:
                await asyncio.wait_for(self._changed.wait(), HEARTBEAT_SEC)
            except TimeoutError:
                yield ": 接続の確認\n\n"
