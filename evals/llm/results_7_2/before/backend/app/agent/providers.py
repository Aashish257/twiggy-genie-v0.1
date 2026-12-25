"""Ollama, and the providers with an OpenAI-compatible API (Gemini and Groq)."""

import asyncio
import json
import re
import time
from collections.abc import Sequence
from typing import Any

import httpx

from app.agent.llm import (
    Completion,
    ContextTooLong,
    FallbackProvider,
    LLMError,
    LLMProvider,
    MalformedAnswer,
    Message,
    OnText,
    Tool,
    ToolCall,
)
from app.config import AgentSettings

MAX_OUTPUT_TOKENS = 400
_THINKING = re.compile(r"<think>.*?(</think>|\Z)", re.DOTALL)

# Google's documented placeholder for calls that did not come from Gemini, which
# happens when Gemini takes over from another provider in the middle of a turn.
_NO_SIGNATURE = "skip_thought_signature_validator"


async def _post(
    http: httpx.AsyncClient, url: str, body: dict[str, Any], timeout: float, **options: Any
) -> dict[str, Any]:
    try:
        # httpx limits each network step; this limits the whole request.
        async with asyncio.timeout(timeout):
            response = await http.post(url, json=body, timeout=timeout, **options)
    except (httpx.HTTPError, TimeoutError) as error:
        raise LLMError(type(error).__name__) from error
    _check_status(response.status_code, response.text)
    try:
        data = response.json()
    except ValueError as error:
        raise LLMError("the response was not JSON") from error
    if not isinstance(data, dict):
        raise LLMError("the response was not an object")
    return data


# How Ollama reports a tool call that it could not parse
_UNREADABLE = re.compile(r"element type|tool call|XML syntax|pars(?:e|ing)|invalid character", re.IGNORECASE)


def _check_status(status: int, text: str) -> None:
    if status != 200:
        if status == 500 and _UNREADABLE.search(text):
            raise MalformedAnswer("the model wrote an unreadable tool call")
        if status in (400, 413) and "context" in text:
            raise ContextTooLong("the prompt is longer than the model's context")
        raise LLMError(f"HTTP {status}")


async def _stream_ollama(
    http: httpx.AsyncClient, url: str, body: dict[str, Any], timeout: float, on_text: OnText
) -> dict[str, Any]:
    """Like _post, but reports the text as it arrives. Returns the same shape."""
    text, calls = "", []
    try:
        async with (
            asyncio.timeout(timeout),
            http.stream("POST", url, json=body | {"stream": True}, timeout=timeout) as response,
        ):
            if response.status_code != 200:
                _check_status(response.status_code, (await response.aread()).decode(errors="replace"))
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                part = json.loads(line)
                if "error" in part:
                    if _UNREADABLE.search(str(part["error"])):
                        raise MalformedAnswer("the model wrote an unreadable tool call")
                    raise LLMError("the model stopped with an error")
                message = part.get("message") or {}
                calls += message.get("tool_calls") or []
                if message.get("content"):
                    text += message["content"]
                    on_text(text)
                if part.get("done"):
                    return part | {"message": {"content": text, "tool_calls": calls}}
    except (httpx.HTTPError, TimeoutError) as error:
        raise LLMError(type(error).__name__) from error
    except (ValueError, TypeError, AttributeError) as error:
        raise LLMError("the response had an unexpected shape") from error
    raise LLMError("the answer stopped before it was complete")


def _arguments(value: Any) -> dict[str, Any] | None:
    if isinstance(value, str):
        try:
            value = json.loads(value or "{}")
        except (ValueError, RecursionError):
            return None
    return value if isinstance(value, dict) else None


def _functions(tools: Sequence[Tool]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }
        for tool in tools
    ]


class OllamaProvider:
    name = "ollama"

    def __init__(
        self, http: httpx.AsyncClient, url: str, model: str, context_tokens: int, think: bool
    ) -> None:
        self.model = model
        self._http, self._url = http, url.rstrip("/") + "/api/chat"
        self._context_tokens, self._think = context_tokens, think

    async def complete(
        self,
        messages: Sequence[Message],
        tools: Sequence[Tool],
        timeout: float,
        on_text: OnText | None = None,
        schema: dict[str, Any] | None = None,
    ) -> Completion:
        started = time.monotonic()
        body = {
            "model": self.model,
            "messages": [self._message(message) for message in messages],
            "tools": _functions(tools),
            "stream": False,
            "think": self._think,
            # Fail clearly instead of silently dropping the start of the prompt.
            "truncate": False,
            "shift": False,
            "keep_alive": "30m",
            "options": {
                "temperature": 0,
                "presence_penalty": 0,
                "num_ctx": self._context_tokens,
                # Thinking counts as output, so it needs more room.
                "num_predict": MAX_OUTPUT_TOKENS * (3 if self._think else 1),
            },
        }
        if schema:
            body |= {"format": schema, "tools": [], "think": False}
        # While thinking, the text could still hold reasoning, which users must not see.
        if on_text and not self._think:
            data = await _stream_ollama(self._http, self._url, body, timeout, on_text)
        else:
            data = await _post(self._http, self._url, body, timeout)
        try:
            message = data["message"]
            calls = tuple(
                ToolCall(
                    str(call.get("id") or f"call_{index}"),
                    str(call["function"]["name"]),
                    _arguments(call["function"].get("arguments") or {}),
                )
                for index, call in enumerate(message.get("tool_calls") or [])
            )
            text = message.get("content") or ""
        except (KeyError, TypeError, AttributeError) as error:
            raise LLMError("the response had an unexpected shape") from error
        return Completion(
            _THINKING.sub("", text).strip(),
            calls,
            self.name,
            self.model,
            data.get("prompt_eval_count") or 0,
            data.get("eval_count") or 0,
            (data.get("eval_duration") or 0) / 1e9 or None,
            time.monotonic() - started,
        )

    @staticmethod
    def _message(message: Message) -> dict[str, Any]:
        result: dict[str, Any] = {"role": message.role, "content": message.content}
        if message.tool_calls:
            result["tool_calls"] = [
                {"id": call.id, "function": {"name": call.name, "arguments": call.arguments or {}}}
                for call in message.tool_calls
            ]
        if message.answers:
            result |= {"tool_name": message.answers.name, "tool_call_id": message.answers.id}
        return result


class OpenAICompatibleProvider:
    def __init__(
        self, http: httpx.AsyncClient, name: str, url: str, model: str, api_key: str
    ) -> None:
        self.name, self.model = name, model
        self._http, self._url = http, url
        self._headers = {"Authorization": f"Bearer {api_key}"}

    async def complete(
        self,
        messages: Sequence[Message],
        tools: Sequence[Tool],
        timeout: float,
        on_text: OnText | None = None,
        schema: dict[str, Any] | None = None,
    ) -> Completion:
        started = time.monotonic()
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [self._message(message) for message in messages],
            "temperature": 0,
            # Leaves room for models that count hidden reasoning as output.
            "max_tokens": MAX_OUTPUT_TOKENS * 4,
        }
        if tools:
            body["tools"] = _functions(tools)
        if schema:
            body["response_format"] = {"type": "json_object"}
        data = await _post(self._http, self._url, body, timeout, headers=self._headers)
        try:
            message = data["choices"][0]["message"]
            calls = tuple(
                ToolCall(
                    str(call.get("id") or f"call_{index}"),
                    str(call["function"]["name"]),
                    _arguments(call["function"].get("arguments") or "{}"),
                    ((call.get("extra_content") or {}).get("google") or {}).get(
                        "thought_signature"
                    ),
                )
                for index, call in enumerate(message.get("tool_calls") or [])
            )
            text = message.get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError) as error:
            raise LLMError("the response had an unexpected shape") from error
        usage = data.get("usage") or {}
        return Completion(
            _THINKING.sub("", text).strip(),
            calls,
            self.name,
            self.model,
            usage.get("prompt_tokens") or 0,
            usage.get("completion_tokens") or 0,
            None,
            time.monotonic() - started,
        )

    def _message(self, message: Message) -> dict[str, Any]:
        result: dict[str, Any] = {"role": message.role, "content": message.content}
        if message.tool_calls:
            result["tool_calls"] = [self._call(call) for call in message.tool_calls]
        if message.answers:
            result["tool_call_id"] = message.answers.id
        return result

    def _call(self, call: ToolCall) -> dict[str, Any]:
        result: dict[str, Any] = {
            "id": call.id,
            "type": "function",
            "function": {"name": call.name, "arguments": json.dumps(call.arguments or {})},
        }
        if self.name == "gemini":
            signature = call.signature or _NO_SIGNATURE
            result["extra_content"] = {"google": {"thought_signature": signature}}
        return result


_OPENAI_COMPATIBLE_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
}


def build_llm(settings: AgentSettings, http: httpx.AsyncClient) -> LLMProvider:
    """The chosen provider, followed by any fallbacks the operator has turned on."""
    names = dict.fromkeys([settings.llm_provider, *settings.llm_fallbacks])
    providers: list[LLMProvider] = []
    for name in names:
        if name == "ollama":
            providers.append(
                OllamaProvider(
                    http,
                    settings.ollama_url,
                    settings.ollama_model,
                    settings.llm_context_tokens,
                    settings.llm_think,
                )
            )
        else:
            model, key = settings.cloud_credentials(name)
            providers.append(
                OpenAICompatibleProvider(http, name, _OPENAI_COMPATIBLE_URLS[name], model, key)
            )
    return providers[0] if len(providers) == 1 else FallbackProvider(providers)
