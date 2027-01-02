"""OpenAI-compatible chat client for the Muse-Glimmer local server.

Muse-Glimmer is served by ExLlamaV3 through TabbyAPI on an OpenAI-compatible
endpoint (``/v1/chat/completions``); it is not an Ollama model. This client
exposes the same ``chat()`` contract as ``OllamaClient`` (Ollama-shaped
messages and stream chunks) so the RAG pipeline and the agentic race
engineer work unchanged.

The server always thinks first: thinking arrives in ``reasoning_content``
and only ``content`` is the answer. When thinking uses up ``max_tokens`` the
server replies HTTP 200 with ``content: null`` and ``finish_reason: "length"``;
that raises ``LLMResponseError`` instead of returning an empty answer.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "http://127.0.0.1:8020/v1"
DEFAULT_MODEL = "muse-glimmer"
DEFAULT_TIMEOUT = 600.0  # seconds -- hard questions can take minutes
DEFAULT_MAX_TOKENS = 4096
DEFAULT_REASONING_EFFORT = "low"


class LLMResponseError(RuntimeError):
    """Raised when the model returns no usable answer."""


class OpenAICompatClient:
    """Async client for an OpenAI-compatible ``/chat/completions`` endpoint.

    Sends no sampling values (the server applies its recommended defaults)
    and no API key. ``options`` and ``think`` are accepted for interface
    compatibility with ``OllamaClient`` and ignored.

    Args:
        base_url: OpenAI-compatible base URL, including ``/v1``.
        timeout: Request timeout in seconds.
        max_tokens: Answer plus thinking budget.
        reasoning_effort: One of low, medium, high or xhigh.
    """

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._max_tokens = max_tokens
        self._reasoning_effort = reasoning_effort
        self._client = httpx.AsyncClient(timeout=self._timeout)

    async def chat(
        self,
        model: str = DEFAULT_MODEL,
        messages: list[dict[str, Any]] | None = None,
        options: dict[str, Any] | None = None,
        think: bool = False,
        stream: bool = False,
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | AsyncIterator[dict[str, Any]]:
        """Send a chat request to the OpenAI-compatible server.

        Args:
            model: Model name (the server ignores it, ``muse-glimmer`` is the preset).
            messages: List of {role, content} message dicts (Ollama or OpenAI shape).
            options: Ignored -- Muse-Glimmer keeps the server's sampling defaults.
            think: Ignored -- the model always thinks, kept for interface parity.
            stream: Whether to stream the response.
            tools: Optional list of OpenAI-style tool definitions.

        Returns:
            If stream=False: Ollama-shaped response dict with message.content.
            If stream=True: async iterator of Ollama-shaped chunk dicts.

        Raises:
            LLMResponseError: On an empty answer, including when thinking used up max_tokens.
            Exception: On non-200 responses or connection errors.
        """
        payload: dict[str, Any] = {
            "model": model,
            "messages": self._to_openai_messages(messages or []),
            "max_tokens": self._max_tokens,
            "reasoning_effort": self._reasoning_effort,
            "stream": stream,
        }
        if tools:
            payload["tools"] = tools

        url = f"{self._base_url}/chat/completions"

        if stream:
            return self._stream_chat(url, payload)
        return await self._blocking_chat(url, payload)

    async def _blocking_chat(self, url: str, payload: dict) -> dict[str, Any]:
        """Non-streaming chat request."""
        response = await self._client.post(url, json=payload)
        response.raise_for_status()
        data = response.json()
        choices = data.get("choices") or []
        if not choices:
            raise LLMResponseError("Muse-Glimmer returned no choices.")
        choice = choices[0]
        message = choice.get("message") or {}
        content = message.get("content")
        tool_calls = message.get("tool_calls")
        finish_reason = choice.get("finish_reason")
        if not tool_calls and not (isinstance(content, str) and content.strip()):
            raise LLMResponseError(self._empty_answer_message(finish_reason))

        result_message: dict[str, Any] = {"role": "assistant", "content": content or ""}
        if tool_calls:
            result_message["tool_calls"] = tool_calls
        return {"message": result_message, "done": True, "finish_reason": finish_reason}

    async def _stream_chat(self, url: str, payload: dict) -> AsyncIterator[dict[str, Any]]:
        """Streaming chat request -- yields Ollama-shaped chunks as they arrive."""
        emitted = False
        finish_reason = None
        async with self._client.stream("POST", url, json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                line = line.strip()
                if not line.startswith("data:"):
                    continue
                data = line[len("data:") :].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    logger.warning("Failed to parse OpenAI stream chunk: %s", data[:100])
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                choice = choices[0]
                if choice.get("finish_reason"):
                    finish_reason = choice["finish_reason"]
                content = (choice.get("delta") or {}).get("content")
                if content:
                    emitted = True
                    yield {"message": {"role": "assistant", "content": content}, "done": False}

        if not emitted:
            raise LLMResponseError(self._empty_answer_message(finish_reason))
        yield {"message": {"role": "assistant", "content": ""}, "done": True, "finish_reason": finish_reason}

    def _empty_answer_message(self, finish_reason: str | None) -> str:
        if finish_reason == "length":
            return (
                "Muse-Glimmer used its whole token budget while thinking and returned no answer "
                f"(finish_reason=length, max_tokens={self._max_tokens}). "
                "Raise MUSE_MAX_TOKENS (4096 or more) or lower MUSE_REASONING_EFFORT."
            )
        return f"Muse-Glimmer returned an empty answer (finish_reason={finish_reason})."

    @staticmethod
    def _to_openai_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Translate the repo's Ollama-shaped history into OpenAI chat messages."""
        converted: list[dict[str, Any]] = []
        pending_ids: list[str] = []
        pending_names: list[str] = []
        for index, msg in enumerate(messages):
            role = msg.get("role")
            if role == "assistant" and msg.get("tool_calls"):
                tool_calls: list[dict[str, Any]] = []
                pending_ids = []
                pending_names = []
                for call_index, call in enumerate(msg["tool_calls"]):
                    function = call.get("function", {})
                    call_id = call.get("id") or f"call_{index}_{call_index}"
                    arguments = function.get("arguments")
                    if not isinstance(arguments, str):
                        arguments = json.dumps(arguments or {})
                    pending_ids.append(call_id)
                    pending_names.append(function.get("name", ""))
                    tool_calls.append(
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {"name": function.get("name", ""), "arguments": arguments},
                        }
                    )
                converted.append(
                    {
                        "role": "assistant",
                        "content": msg.get("content") or None,
                        "tool_calls": tool_calls,
                    }
                )
            elif role == "tool":
                entry: dict[str, Any] = {"role": "tool", "content": msg.get("content", "")}
                if msg.get("tool_call_id"):
                    entry["tool_call_id"] = msg["tool_call_id"]
                elif pending_ids:
                    entry["tool_call_id"] = pending_ids.pop(0)
                    name = pending_names.pop(0)
                    if name:
                        entry["name"] = name
                converted.append(entry)
            else:
                entry = {"role": role, "content": msg.get("content", "")}
                for key, value in msg.items():
                    if key not in {"role", "content", "tool_calls"}:
                        entry[key] = value
                converted.append(entry)
        return converted

    async def health(self) -> bool:
        """Check if the OpenAI-compatible server is reachable."""
        try:
            response = await self._client.get(f"{self._base_url}/models")
            return response.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> list[str]:
        """List models the OpenAI-compatible server reports."""
        response = await self._client.get(f"{self._base_url}/models")
        response.raise_for_status()
        data = response.json()
        return [m["id"] for m in data.get("data", [])]

    async def close(self) -> None:
        """Close the underlying HTTP client and release connections."""
        await self._client.aclose()
