"""Claude Code への質問。起動役が用意した窓口（arena/launcher/claude_bridge.py）としか通信しない。"""

import json
import os
import time
from typing import TYPE_CHECKING

import httpx
from fastapi import HTTPException

from arena.shared.auth import CLAUDE_KEY, KEY_HEADER, load_key
from arena.shared.limits import LLM_TIMEOUT_SEC
from arena.shared.locked_client import LockedClient
from arena.shared.topology import Mode, current_mode

if TYPE_CHECKING:
    from arena.llm_gateway.app import Completion


class ClaudeCode:
    label = "Claude Code"

    def __init__(self, model: str, client: LockedClient | None, missing: str = ""):
        """client が無ければ使えない。その理由を missing に入れる。"""
        self.model, self.client, self.missing = model, client, missing

    async def status(self) -> dict:
        info = {"provider": "claude", "label": self.label, "model": self.model, "ready": False, "detail": self.missing}
        if self.client is None:
            return info
        try:
            answer = (await self.client.request("GET", "/status", timeout=8)).json()
            return {**info, "ready": answer["ready"], "detail": answer["detail"]}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return {**info, "detail": "Claude Code の窓口に接続できません"}

    async def complete(self, ask: "Completion") -> dict:
        if self.client is None:
            raise HTTPException(503, self.missing)
        started = time.monotonic()
        body = {"system": ask.system, "user": ask.user, "schema": ask.json_schema}
        try:
            response = await self.client.request("POST", "/ask", json=body)
            answer = response.json()
        except (httpx.HTTPError, ValueError):
            raise HTTPException(503, "Claude Code の窓口に接続できません") from None
        if response.status_code != 200:
            raise HTTPException(502, str(answer.get("detail", ""))[:300])
        content = json.dumps(answer["answer"], ensure_ascii=False)
        return {"content": content, "model": self.model, "seconds": round(time.monotonic() - started, 1)}


def build_claude() -> ClaudeCode:
    model = os.environ.get("CLAUDE_MODEL", "")
    if current_mode() is Mode.DOCKER:
        return ClaudeCode(model, None, "Claude Code を使えるのは、Docker なし版だけです")
    if not os.environ.get(CLAUDE_KEY):
        return ClaudeCode(model, None, "この PC に Claude Code が見つかりません")
    client = LockedClient(
        "llm_gateway", "claude_bridge", headers={KEY_HEADER: load_key(CLAUDE_KEY)}, timeout=LLM_TIMEOUT_SEC + 5,
    )
    return ClaudeCode(model, client)
