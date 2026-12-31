"""PC 内の LLM への中継。

送信先は LM Studio か Ollama に固定で、選べるのは名前だけ（URL は設定できない）。
モデルも起動時に 1 つに決め、エージェントからは変えられない。
"""

import asyncio
import os
import time

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from arena.shared.limits import LLM_MAX_OUTPUT_TOKENS, LLM_MAX_PROMPT_CHARS, LLM_TIMEOUT_SEC
from arena.shared.locked_client import LockedClient
from arena.shared.topology import LLM_PORTS

DEFAULT_PROVIDER = "lmstudio"
DEFAULT_MODELS = {"lmstudio": "google/gemma-4-e4b", "ollama": "gemma4:e4b"}
LABELS = {"lmstudio": "LM Studio", "ollama": "Ollama"}


class Completion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    system: str = Field(max_length=6000)
    user: str = Field(max_length=LLM_MAX_PROMPT_CHARS)
    schema_name: str = Field(pattern=r"^[a-z_]{1,40}$")
    json_schema: dict = Field(alias="schema")


class Upstream:
    def __init__(self, provider: str, model: str, client: LockedClient):
        self.provider, self.model, self.client = provider, model, client
        self.label = LABELS[provider]
        self._turn = asyncio.Lock()  # ローカルの LLM には、1 件ずつ質問する

    async def status(self) -> dict:
        info = {"provider": self.provider, "label": self.label, "model": self.model, "ready": False, "detail": ""}
        try:
            response = await self.client.request("GET", "/v1/models", timeout=httpx.Timeout(5, connect=1))
            names = [m["id"] for m in response.json()["data"]]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return {**info, "detail": f"{self.label} のサーバーに接続できません"}
        if self.model not in names:
            # 勝手に別のモデルを選ぶと、大きなモデルを読み込んで PC を重くするおそれがある
            return {**info, "detail": f"{self.label} にモデル {self.model} がありません"}
        return {**info, "ready": True}

    async def complete(self, ask: Completion) -> dict:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": ask.system}, {"role": "user", "content": ask.user}],
            "temperature": 0.4,
            "max_tokens": LLM_MAX_OUTPUT_TOKENS,
            "stream": False,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": ask.schema_name, "strict": True, "schema": ask.json_schema},
            },
        }
        async with self._turn:
            started = time.monotonic()
            try:
                response = await self.client.request("POST", "/v1/chat/completions", json=payload)
            except httpx.TimeoutException:
                raise HTTPException(504, f"{self.label} の回答が {LLM_TIMEOUT_SEC} 秒以内に終わりませんでした") from None
            except httpx.HTTPError:
                raise HTTPException(503, f"{self.label} のサーバーに接続できません") from None
        if response.status_code != 200:
            raise HTTPException(502, f"{self.label} がエラーを返しました: {_error_text(response)}")
        try:
            choice = response.json()["choices"][0]
            content = choice["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError):
            raise HTTPException(502, f"{self.label} の回答の形が想定と違います") from None
        if choice.get("finish_reason") == "length":
            raise HTTPException(502, "LLM の回答が長すぎて、途中で切れました")
        return {"content": content, "model": self.model, "seconds": round(time.monotonic() - started, 1)}


def _error_text(response: httpx.Response) -> str:
    try:
        error = response.json().get("error", "")
        text = error.get("message", "") if isinstance(error, dict) else str(error)
    except (ValueError, AttributeError):
        text = ""
    return (text or f"HTTP {response.status_code}")[:200]


def create_app(upstream: Upstream) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/status")
    async def status():
        return await upstream.status()

    @app.post("/complete")
    async def complete(ask: Completion):
        return await upstream.complete(ask)

    return app


def build_upstream() -> Upstream:
    provider = os.environ.get("LLM_PROVIDER") or DEFAULT_PROVIDER
    if provider not in LLM_PORTS:
        raise RuntimeError(f"LLM_PROVIDER は {' か '.join(LLM_PORTS)} です（指定値: {provider}）")
    model = os.environ.get("LLM_MODEL") or DEFAULT_MODELS[provider]
    return Upstream(provider, model, LockedClient("llm_gateway", provider, timeout=LLM_TIMEOUT_SEC))


def main() -> None:
    from arena.shared.service import run_services

    run_services("llm_gateway", {"llm_gateway": create_app(build_upstream())})
