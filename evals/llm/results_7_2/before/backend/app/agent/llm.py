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
    """Tries each provider in turn, within one shared time limit."""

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
        for provider in self._providers:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                return await provider.complete(messages, tools, remaining, on_text, schema)
            except ContextTooLong:
                raise  # The agent can shorten the conversation and ask the same model.
            except LLMError as failure:
                logger.warning("LLM provider %s failed: %s", provider.name, failure)
                error = failure
        raise error
