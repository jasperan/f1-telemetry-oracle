"""Tests for the Muse-Glimmer option (OpenAI-compatible chat client + provider selection)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from api.config import Settings
from api.main import build_llm_client, create_app
from api.services.agent import RaceEngineerAgent
from api.services.ollama import OllamaClient
from api.services.openai_compat import LLMResponseError, OpenAICompatClient
from tests.unit.api.mock_pool import FakePool

BASE = "http://127.0.0.1:8020/v1"


def _completion(content=None, *, reasoning=None, finish_reason="stop", tool_calls=None):
    message = {"role": "assistant", "content": content}
    if reasoning is not None:
        message["reasoning_content"] = reasoning
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    return {"choices": [{"message": message, "finish_reason": finish_reason}]}


class TestSettings:
    def test_defaults_stay_on_ollama(self):
        s = Settings(_env_file=None)
        assert s.llm_provider == "ollama"
        assert s.llm_model == "qwen3.5:35b-a3b"
        assert s.muse_base_url == "http://127.0.0.1:8020/v1"
        assert s.muse_model == "muse-glimmer"
        assert s.muse_timeout == 600.0
        assert s.muse_max_tokens == 4096
        assert s.muse_reasoning_effort == "low"

    def test_muse_provider_selects_muse_model(self, monkeypatch):
        monkeypatch.setenv("LLM_PROVIDER", "muse-glimmer")
        s = Settings(_env_file=None)
        assert s.llm_provider == "muse-glimmer"
        assert s.llm_model == "muse-glimmer"

    def test_provider_accepts_only_known_values(self):
        with pytest.raises(ValueError):
            Settings(_env_file=None, llm_provider="something-else")

    @pytest.mark.asyncio
    async def test_factory_picks_client_by_provider(self, monkeypatch):
        from api import main

        monkeypatch.setattr(main.settings, "llm_provider", "ollama")
        default_client = build_llm_client()
        assert isinstance(default_client, OllamaClient)
        await default_client.close()

        monkeypatch.setattr(main.settings, "llm_provider", "muse-glimmer")
        muse_client = build_llm_client()
        assert isinstance(muse_client, OpenAICompatClient)
        await muse_client.close()


class TestOpenAICompatClient:
    @pytest.mark.asyncio
    @respx.mock
    async def test_request_shape_and_reasoning_split(self):
        route = respx.post(f"{BASE}/chat/completions").mock(
            return_value=httpx.Response(
                200,
                json=_completion("Pit on lap 18.", reasoning="Let me think about tire deg..."),
            )
        )
        client = OpenAICompatClient(base_url=BASE)
        try:
            result = await client.chat(
                model="muse-glimmer",
                messages=[{"role": "user", "content": "When should I pit?"}],
                options={"temperature": 0.0},
                think=False,
            )
        finally:
            await client.close()

        assert result["message"]["content"] == "Pit on lap 18."
        assert "reasoning_content" not in result["message"]
        assert "think" not in result["message"]["content"].lower()

        body = json.loads(route.calls[0].request.content)
        assert body["model"] == "muse-glimmer"
        assert body["max_tokens"] == 4096
        assert body["reasoning_effort"] == "low"
        assert body["stream"] is False
        assert "options" not in body
        assert "temperature" not in body
        assert "top_p" not in body
        assert "think" not in body
        assert "authorization" not in route.calls[0].request.headers

    @pytest.mark.asyncio
    @respx.mock
    async def test_null_content_at_length_raises_clear_error(self):
        respx.post(f"{BASE}/chat/completions").mock(
            return_value=httpx.Response(200, json=_completion(None, finish_reason="length"))
        )
        client = OpenAICompatClient(base_url=BASE, max_tokens=64)
        try:
            with pytest.raises(LLMResponseError) as excinfo:
                await client.chat(model="muse-glimmer", messages=[{"role": "user", "content": "hi"}])
        finally:
            await client.close()

        message = str(excinfo.value)
        assert "finish_reason=length" in message
        assert "MUSE_MAX_TOKENS" in message
        assert "64" in message

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_content_raises_clear_error(self):
        respx.post(f"{BASE}/chat/completions").mock(
            return_value=httpx.Response(200, json=_completion("", finish_reason="stop"))
        )
        client = OpenAICompatClient(base_url=BASE)
        try:
            with pytest.raises(LLMResponseError, match="empty answer"):
                await client.chat(model="muse-glimmer", messages=[{"role": "user", "content": "hi"}])
        finally:
            await client.close()

    @pytest.mark.asyncio
    @respx.mock
    async def test_streaming_yields_content_only(self):
        sse = (
            'data: {"choices":[{"delta":{"reasoning_content":"thinking"},"finish_reason":null}]}\n\n'
            'data: {"choices":[{"delta":{"content":"Box box"},"finish_reason":null}]}\n\n'
            'data: {"choices":[{"delta":{"content":"."},"finish_reason":null}]}\n\n'
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
            "data: [DONE]\n\n"
        )
        route = respx.post(f"{BASE}/chat/completions").mock(
            return_value=httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)
        )
        client = OpenAICompatClient(base_url=BASE)
        try:
            chunks = [chunk async for chunk in await client.chat(model="muse-glimmer", messages=[], stream=True)]
        finally:
            await client.close()

        assert [c["message"]["content"] for c in chunks if c["message"]["content"]] == ["Box box", "."]
        assert chunks[-1]["done"] is True
        body = json.loads(route.calls[0].request.content)
        assert body["stream"] is True

    @pytest.mark.asyncio
    @respx.mock
    async def test_streaming_length_without_content_raises(self):
        sse = (
            'data: {"choices":[{"delta":{"reasoning_content":"thinking"},"finish_reason":null}]}\n\n'
            'data: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\n'
            "data: [DONE]\n\n"
        )
        respx.post(f"{BASE}/chat/completions").mock(
            return_value=httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)
        )
        client = OpenAICompatClient(base_url=BASE, max_tokens=32)
        try:
            with pytest.raises(LLMResponseError, match="finish_reason=length"):
                _ = [chunk async for chunk in await client.chat(model="muse-glimmer", messages=[], stream=True)]
        finally:
            await client.close()

    @pytest.mark.asyncio
    @respx.mock
    async def test_health_and_models_use_openai_endpoint(self):
        models_route = respx.get(f"{BASE}/models").mock(
            return_value=httpx.Response(200, json={"data": [{"id": "muse-glimmer"}]})
        )
        tags_route = respx.get("http://127.0.0.1:8020/api/tags").mock(return_value=httpx.Response(404))
        client = OpenAICompatClient(base_url=BASE)
        try:
            assert await client.health() is True
            assert await client.list_models() == ["muse-glimmer"]
        finally:
            await client.close()
        assert models_route.called
        assert not tags_route.called

    @pytest.mark.asyncio
    @respx.mock
    async def test_agent_tool_loop_translates_tool_messages(self):
        calls: list[dict] = []

        def responder(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            calls.append(body)
            if len(calls) == 1:
                return httpx.Response(
                    200,
                    json=_completion(
                        None,
                        tool_calls=[
                            {
                                "id": "call_abc",
                                "type": "function",
                                "function": {
                                    "name": "predict_tire_life",
                                    "arguments": json.dumps({"tire_compound": "SOFT", "tire_age_laps": 12}),
                                },
                            }
                        ],
                    ),
                )
            return httpx.Response(200, json=_completion("About 12 laps of life left."))

        respx.post(f"{BASE}/chat/completions").mock(side_effect=responder)
        client = OpenAICompatClient(base_url=BASE)
        try:
            agent = RaceEngineerAgent(pool=FakePool(), ollama_client=client, model="muse-glimmer")
            result = await agent.run("How much tire life left?")
        finally:
            await client.close()

        assert result.response == "About 12 laps of life left."
        assert result.tool_calls == ["predict_tire_life"]
        assert result.iterations == 2
        assert len(calls) == 2
        second_messages = calls[1]["messages"]
        assistant_tool = next(m for m in second_messages if m["role"] == "assistant" and m.get("tool_calls"))
        assert assistant_tool["tool_calls"][0]["id"] == "call_abc"
        tool_msg = next(m for m in second_messages if m["role"] == "tool")
        assert tool_msg["tool_call_id"] == "call_abc"
        assert tool_msg["name"] == "predict_tire_life"


class TestChatErrorSurfacing:
    def test_rest_returns_502_with_detail_on_llm_response_error(self):
        app = create_app()
        app.state.query_understanding = AsyncMock()
        app.state.query_understanding.parse.side_effect = LLMResponseError(
            "Muse-Glimmer used its whole token budget while thinking and returned no answer "
            "(finish_reason=length, max_tokens=16). Raise MUSE_MAX_TOKENS (4096 or more)."
        )
        app.state.context_assembler = AsyncMock()
        app.state.response_generator = AsyncMock()
        app.state.agent = None

        client = TestClient(app)
        response = client.post("/api/chat/message", json={"message": "When should I pit?"})
        assert response.status_code == 502
        assert "finish_reason=length" in response.json()["detail"]
