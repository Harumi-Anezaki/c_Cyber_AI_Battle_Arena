"""エージェントが LLM に質問するための窓口。中継（llm-gateway）としか通信しない。"""

import json
import re

import httpx

from arena.shared.limits import LLM_MAX_PROMPT_CHARS, LLM_TIMEOUT_SEC
from arena.shared.locked_client import LockedClient

_THINKING = re.compile(r"<think>.*?</think>|<\|channel>thought.*?<channel\|>", re.S)


class LLMUnavailable(RuntimeError):
    """LLM が使えない、または使える形の回答を返さなかった。"""


def parse_json_object(text: str) -> dict:
    """回答から JSON を取り出す。前後に説明や ``` が付いていても読む。"""
    cleaned = _THINKING.sub("", text)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end < start:
        raise LLMUnavailable("回答に JSON がありません")
    try:
        value = json.loads(cleaned[start:end + 1])
    except ValueError as exc:
        raise LLMUnavailable("回答の JSON が壊れています") from exc
    if not isinstance(value, dict):
        raise LLMUnavailable("回答の JSON が想定の形ではありません")
    return value


class LLMClient:
    def __init__(self, role: str, transport: httpx.AsyncBaseTransport | None = None):
        self._client = LockedClient(role, "llm_gateway", timeout=LLM_TIMEOUT_SEC + 10, transport=transport)

    async def ask(self, *, system: str, user: str, name: str, schema: dict, engine: str = "local") -> dict:
        body = {"system": system, "user": user[:LLM_MAX_PROMPT_CHARS], "schema_name": name, "schema": schema, "engine": engine}
        try:
            response = await self._client.request("POST", "/complete", json=body)
        except httpx.HTTPError as exc:
            raise LLMUnavailable(f"LLM の中継に接続できません（{type(exc).__name__}）") from exc
        if response.status_code != 200:
            try:
                detail = str(response.json().get("detail", ""))
            except ValueError:
                detail = ""
            raise LLMUnavailable(detail or f"LLM の中継が {response.status_code} を返しました")
        return parse_json_object(response.json()["content"])

    async def aclose(self) -> None:
        await self._client.aclose()
