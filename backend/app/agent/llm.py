"""What the agent needs from a language model, whoever provides it."""

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """The model gave no usable answer. Asking again is safe: a completion changes nothing."""


class ContextTooLong(LLMError):
    pass


class MalformedAnswer(LLMError):
    """The model wrote a tool call that could not be read, so no tool was run."""


class Busy(LLMError):
    """The provider is overloaded or its limit is reached (HTTP 429 or 5xx)."""

    def __init__(self, message: str, wait: float | None, whole_day: bool) -> None:
        super().__init__(message)
        self.wait, self.whole_day = wait, whole_day  # wait: the seconds that the provider asks for


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] | None  # None if the model did not write a valid JSON object
    signature: str | None = None  # Gemini needs this back with the call


@dataclass(frozen=True)
class Message:
    role: str  # system, user, assistant or tool
    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    answers: ToolCall | None = None  # for the tool role: the call this is the result of


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class Completion:
    text: str
    tool_calls: tuple[ToolCall, ...]
    provider: str
    model: str
    prompt_tokens: int = 0
    output_tokens: int = 0
    # Time spent writing the output, if the provider reports it
    output_seconds: float | None = None
    seconds: float = field(default=0, compare=False)


# Receives all the text written so far, each time there is more
OnText = Callable[[str], None]


class LLMProvider(Protocol):
    name: str
    model: str

    async def complete(
        self,
        messages: Sequence[Message],
        tools: Sequence[Tool],
        timeout: float,
        on_text: OnText | None = None,
        schema: dict[str, Any] | None = None,
    ) -> Completion:
        """A provider that cannot stream may ignore on_text. With a schema, the text is JSON; the
        caller still has to check it, because not every provider enforces the schema."""
        ...


class FallbackProvider:
    """Tries each provider in turn, within one shared time limit. Only questions to a model are asked
    again. The tools, and so orders, are never run by a provider."""

    def __init__(self, providers: Sequence[LLMProvider]) -> None:
        self._providers = providers
        self.name, self.model = providers[0].name, providers[0].model

    async def complete(
        self,
        messages: Sequence[Message],
        tools: Sequence[Tool],
        timeout: float,
        on_text: OnText | None = None,
        schema: dict[str, Any] | None = None,
    ) -> Completion:
        deadline = time.monotonic() + timeout
        error = LLMError("no time left")
        for index, provider in enumerate(self._providers):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            if index + 1 < len(self._providers):
                remaining /= 2  # One that hangs must leave time for the next.
            try:
                return await provider.complete(messages, tools, remaining, on_text, schema)
            except ContextTooLong:
                raise  # The agent can shorten the conversation and ask the same model.
            except LLMError as failure:
                logger.warning("LLM provider %s failed: %s", provider.name, failure)
                error = failure
        raise error
