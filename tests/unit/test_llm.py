import asyncio
import json

import httpx
import pytest
from fastapi import HTTPException

from arena.llm_gateway.app import Completion, Upstream, build_upstream
from arena.shared.llm_client import LLMClient, LLMUnavailable, parse_json_object
from arena.shared.locked_client import LockedClient

ASK = {"system": "s", "user": "u", "name": "attack_plan", "schema": {"type": "object"}}


def upstream(handler, provider="lmstudio", model="google/gemma-4-e4b") -> Upstream:
    return Upstream(provider, model, LockedClient("llm_gateway", provider, transport=httpx.MockTransport(handler)))


def answer(content: str, finish: str = "stop") -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": finish}]})


def complete(handler):
    ask = Completion(system="s", user="u", schema_name="x", schema={"type": "object"})
    return asyncio.run(upstream(handler).complete(ask))


@pytest.mark.parametrize("text", [
    '{"a": 1}', 'はい。\n```json\n{"a": 1}\n```', '<think>{"b": 2}</think>{"a": 1}',
])
def test_json_is_found_in_the_answer(text):
    assert parse_json_object(text) == {"a": 1}


@pytest.mark.parametrize("text", ["", "わかりません", "{壊れた}", "}{"])
def test_answers_without_json_are_refused(text):
    with pytest.raises(LLMUnavailable):
        parse_json_object(text)


def test_request_goes_to_lm_studio_with_the_fixed_model_and_schema():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), json.loads(request.content)))
        return answer("{}")

    assert complete(handler)["content"] == "{}"
    url, body = seen[0]
    assert url == "http://127.0.0.1:1234/v1/chat/completions" and body["model"] == "google/gemma-4-e4b"
    assert body["response_format"]["json_schema"]["schema"] == {"type": "object"}


def test_a_missing_model_is_reported_instead_of_loading_another_one():
    handler = lambda request: httpx.Response(200, json={"data": [{"id": "huge-model"}]})
    status = asyncio.run(upstream(handler).status())
    assert not status["ready"] and "google/gemma-4-e4b がありません" in status["detail"]


def test_status_when_the_server_is_down():
    def handler(request):
        raise httpx.ConnectError("refused")

    status = asyncio.run(upstream(handler).status())
    assert not status["ready"] and "接続できません" in status["detail"]


@pytest.mark.parametrize(("handler", "code"), [
    (lambda r: httpx.Response(400, json={"error": "メモリ不足"}), 502),
    (lambda r: httpx.Response(200, json={}), 502),
    (lambda r: answer("{", "length"), 502),
])
def test_upstream_problems_become_errors(handler, code):
    with pytest.raises(HTTPException) as caught:
        complete(handler)
    assert caught.value.status_code == code


def test_client_turns_gateway_errors_into_llm_unavailable():
    transport = httpx.MockTransport(lambda r: httpx.Response(503, json={"detail": "止まっています"}))
    with pytest.raises(LLMUnavailable, match="止まっています"):
        asyncio.run(LLMClient("defender", transport).ask(**ASK))


def test_provider_can_only_be_chosen_by_name(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    assert (build_upstream().provider, build_upstream().model) == ("ollama", "gemma4:e4b")
    monkeypatch.setenv("LLM_PROVIDER", "https://api.example.com")
    with pytest.raises(RuntimeError, match="lmstudio か ollama"):
        build_upstream()
