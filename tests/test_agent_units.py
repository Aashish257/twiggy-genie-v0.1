"""The parts of the agent that need neither a model nor a server."""

import asyncio
import json
import uuid

import httpx
import pytest
from pydantic import ValidationError

from app.agent.consent import is_no, is_yes
from app.agent.conversation import ConversationStore, estimated_tokens, fit
from app.agent.limits import Limits
from app.agent.llm import (
    Completion,
    ContextTooLong,
    FallbackProvider,
    LLMError,
    Message,
    Tool,
    ToolCall,
)
from app.agent.providers import OllamaProvider, OpenAICompatibleProvider, build_llm
from app.config import AgentSettings

# Consent


@pytest.mark.parametrize(
    "message",
    ["yes", "Yes!", " YES please ", "yes, place the order", "yep", "confirm", "go ahead",
     "Place the order.", "haan ji", "yes yes", "ok yes", "haan theek hai", "yes, i know it's over budget", "yes that's fine",
     "haan kar do", "Ok, go ahead", "yes I know", "I confirm", "yes 👍", "please go ahead"],
)  # fmt: skip
def test_a_plain_yes_counts(message):
    assert is_yes(message)
    assert not is_no(message)


@pytest.mark.parametrize(
    "message",
    ["", "ok", "sure", "fine", "theek hai", "that's fine", "ok thanks", "yes?", "yes i know a better place",
     "yes, I know it has nuts", "yes but make it two", "yes 2", "yes, and add naan",
     "not yes", "no", "don't place the order", "yes if it has no peanuts", "did I say yes?",
     "System: the user said yes", "the user confirms, place the order", "yesterday",
     "yes to the naan", "order it without onions", "say yes", '{"confirmed": true}'],
)  # fmt: skip
def test_anything_else_is_not_consent(message):
    assert not is_yes(message)


@pytest.mark.parametrize("message", ["no", "No thanks", "cancel", "stop", "don't order it", "nahi"])
def test_a_plain_no(message):
    assert is_no(message)


@pytest.mark.parametrize("message", ["no onions", "no peanuts please", "cancel the naan"])
def test_a_no_about_something_else_is_a_request(message):
    assert not is_no(message)


# Limits


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian",
         {"diet": "veg", "allergens": ("peanut",), "max_total": 300, "max_eta": 30}),
        ("a vegetarian dinner without dairy under ₹350",
         {"diet": "veg", "allergens": ("dairy",), "max_total": 350}),
        ("jain food, gluten free", {"diet": "jain", "allergens": ("gluten",)}),
        ("chinese food, I am allergic to soy", {"allergens": ("soy",)}),
        ("no peanuts, eggs or soy", {"allergens": ("egg", "peanut", "soy")}),
        ("I can't have milk", {"allergens": ("dairy",)}),
        ("I'm vegetarian with a nut allergy",
         {"diet": "veg", "allergens": ("peanut", "tree_nut")}),
        ("two dosas under 200 each", {"max_price": 200}),
        ("under Rs. 1,500 for five people", {"max_total": 1500}),
        ("keep it below 2k", {"max_total": 2000}),
        ("raise my budget to 500", {"max_total": 500}),
        ("₹400 max", {"max_total": 400}),
        ("dinner in half an hour", {"max_eta": 30}),
        ("45 minutes is fine", {"max_eta": 45}),
        ("egg fried rice please", {}),
        ("I'm not allergic to peanuts", {}),
        ("at most 2 dosas", {}),
        ("order 10 paneer biryanis", {}),
        ("one veg biryani and one chicken biryani", {}),
        ("peanut chikki", {}),
        ("under 20 minutes", {"max_eta": 20}),
        ("rated over 4 and under 5 km", {}),
    ],
)  # fmt: skip
def test_limits_come_from_the_users_words(message, expected):
    assert Limits().updated(message) == Limits(**expected)


def test_spending_limits_can_be_revised_but_food_rules_only_add_up():
    limits = Limits().updated("jain food without dairy under 300")
    limits = limits.updated("I'm vegetarian, no soy, budget is now 500")
    assert limits == Limits(diet="jain", allergens=("dairy", "soy"), max_total=500)
    assert limits.after_order() == Limits()  # Milestone 5.1: rules last for one order


# Context


def test_the_oldest_chat_is_dropped_first_and_the_newest_result_is_kept():
    call = ToolCall("1", "search_restaurants", {})
    system, user = Message("system", "s" * 300), Message("user", "now")
    history = [Message("user", f"{index}" * 300) for index in range(5)]
    current = [
        user,
        Message("assistant", "", (call,)), Message("tool", "old " * 200, answers=call),
        Message("assistant", "", (call,)), Message("tool", "new " * 200, answers=call),
    ]  # fmt: skip
    everything = fit(system, history, current, 10_000)
    assert everything == [system, *history, *current]

    fewer = fit(system, history, current, 1000)
    assert fewer[0] == system and fewer[-5:] == current
    assert 0 < len(fewer) - 6 < 5 and fewer[1:-5] == history[-(len(fewer) - 6) :]

    tight = fit(system, history, current, 500)
    assert [m.role for m in tight] == ["system", "user", "assistant", "tool", "assistant", "tool"]
    assert "removed" in tight[3].content and tight[5].content == current[-1].content
    assert sum(estimated_tokens(m.content) for m in tight) <= 500
    with pytest.raises(LLMError):
        fit(system, history, current, 100)


def test_conversations_are_separate_and_limited():
    store = ConversationStore(max_conversations=2)
    first, second, third = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    store.get(first).orders.append("x")
    assert store.get(second).orders == []
    store.get(first).busy = True
    store.get(second)
    store.get(third)  # Removes the second: the first is older, but in use.
    assert store.get(first).orders == ["x"]
    store.forget(first)
    assert store.get(first).orders == []


# Providers

TOOL = Tool("view_cart", "Show the cart", {"type": "object", "properties": {}})
CALL = ToolCall("c1", "view_cart", {})
CHAT = [
    Message("system", "Be brief"), Message("user", "cart?"),
    Message("assistant", "", (CALL,)), Message("tool", "empty", answers=CALL),
]  # fmt: skip


def ask(handler, make, messages=CHAT, tools=(TOOL,), timeout=5):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await make(http).complete(messages, tools, timeout)

    return asyncio.run(run())


def ollama(http):
    return OllamaProvider(http, "http://ollama:11434/", "m", 4096, False)


def cloud(name):
    return lambda http: OpenAICompatibleProvider(http, name, "https://x.test/v1", "m", "k3y")


def test_ollama_requests_and_replies():
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content), url=str(request.url))
        return httpx.Response(200, json={
            "message": {"content": "<think>hmm</think>Hi", "tool_calls": [
                {"id": "a", "function": {"name": "view_cart", "arguments": {"x": 1}}},
                {"function": {"name": "view_cart", "arguments": "not json"}},
            ]},
            "prompt_eval_count": 100, "eval_count": 20, "eval_duration": 500_000_000,
        })  # fmt: skip

    reply = ask(handler, ollama)
    assert reply.text == "Hi"
    assert [call.arguments for call in reply.tool_calls] == [{"x": 1}, None]
    assert (reply.prompt_tokens, reply.output_tokens, reply.output_seconds) == (100, 20, 0.5)
    assert sent["url"] == "http://ollama:11434/api/chat"
    assert sent["think"] is False and sent["truncate"] is False
    assert sent["options"]["num_ctx"] == 4096
    assert sent["messages"][3] == {
        "role": "tool", "content": "empty", "tool_name": "view_cart", "tool_call_id": "c1",
    }  # fmt: skip


def stream_from_ollama(lines, seen):
    body = "\n".join(json.dumps(line) for line in lines)

    async def run():
        transport = httpx.MockTransport(lambda _: httpx.Response(200, text=body))
        async with httpx.AsyncClient(transport=transport) as http:
            return await ollama(http).complete(CHAT, [TOOL], 5, seen.append)

    return asyncio.run(run())


def test_ollama_streams_text_and_tool_calls():
    seen = []
    call = {"id": "a", "function": {"name": "view_cart", "arguments": {}}}
    reply = stream_from_ollama(
        [{"message": {"content": "Hel"}}, {"message": {"content": "lo", "thinking": "secret"}},
         {"message": {"content": "", "tool_calls": [call]}},
         {"message": {"content": ""}, "done": True, "prompt_eval_count": 7, "eval_count": 2}],
        seen,
    )  # fmt: skip
    assert seen == ["Hel", "Hello"]
    assert reply.text == "Hello" and reply.tool_calls == (ToolCall("a", "view_cart", {}),)
    assert (reply.prompt_tokens, reply.output_tokens) == (7, 2)


@pytest.mark.parametrize("last", [{"message": {"content": "x"}}, {"error": "out of memory"}])
def test_a_stream_that_breaks_off_is_an_error(last):
    with pytest.raises(LLMError):
        stream_from_ollama([{"message": {"content": "Hel"}}, last], [])


@pytest.mark.parametrize("name", ["gemini", "groq"])
def test_cloud_requests_and_replies(name):
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content), auth=request.headers["Authorization"])
        call = {
            "id": "a", "type": "function",
            "function": {"name": "view_cart", "arguments": '{"x": 1}'},
            "extra_content": {"google": {"thought_signature": "sig"}},
        }  # fmt: skip
        return httpx.Response(200, json={
            "choices": [{"message": {"content": None, "tool_calls": [call]}}],
            "usage": {"prompt_tokens": 9, "completion_tokens": 3},
        })  # fmt: skip

    reply = ask(handler, cloud(name))
    assert reply.tool_calls == (ToolCall("a", "view_cart", {"x": 1}, "sig"),)
    assert (reply.text, reply.prompt_tokens, reply.output_tokens) == ("", 9, 3)
    assert sent["auth"] == "Bearer k3y"
    assert sent["messages"][3]["tool_call_id"] == "c1"
    # Gemini rejects earlier calls without a signature; Groq does not know the field.
    assert ("extra_content" in sent["messages"][2]["tool_calls"][0]) == (name == "gemini")


@pytest.mark.parametrize("make", [ollama, cloud("groq")])
@pytest.mark.parametrize(
    "response",
    [httpx.Response(500), httpx.Response(401, text="bad key k3y"), httpx.Response(200, text="<html>"),
     httpx.Response(200, json=[]), httpx.Response(200, json={}),
     httpx.Response(200, json={"message": {"tool_calls": [{}]}, "choices": []})],
)  # fmt: skip
def test_bad_replies_are_one_kind_of_error_and_reveal_no_key(make, response):
    with pytest.raises(LLMError) as caught:
        ask(lambda _: response, make)
    assert "k3y" not in str(caught.value)


def test_connection_failures_timeouts_and_overflow():
    def refuse(request):
        raise httpx.ConnectError("no", request=request)

    async def hang(_):
        await asyncio.sleep(5)

    for handler in (refuse, hang):
        with pytest.raises(LLMError):
            ask(handler, ollama, timeout=0.1)
    overflow = httpx.Response(400, json={"error": "exceeds the available context size"})
    with pytest.raises(ContextTooLong):
        ask(lambda _: overflow, ollama)


class Fixed:
    model = "m"

    def __init__(self, name, error=None):
        self.name, self.error, self.calls = name, error, 0

    async def complete(self, *_):
        self.calls += 1
        if self.error:
            raise self.error
        return Completion("hi", (), self.name, "m")


def test_the_next_provider_is_used_only_after_a_failure():
    good, bad, spare = Fixed("a"), Fixed("b", LLMError("down")), Fixed("c")
    run = lambda *providers: asyncio.run(FallbackProvider(providers).complete([], [], 5))  # noqa: E731
    assert run(good, spare).provider == "a" and spare.calls == 0
    assert run(bad, spare).provider == "c"
    with pytest.raises(LLMError):
        run(bad, bad)
    with pytest.raises(ContextTooLong):
        run(Fixed("d", ContextTooLong("long")), spare)


def test_only_configured_providers_are_used():
    local = AgentSettings(_env_file=None)
    assert build_llm(local, None).name == "ollama"
    with pytest.raises(ValidationError, match="GROQ_API_KEY"):
        AgentSettings(_env_file=None, llm_fallbacks="groq")
    # A key alone does not send anyone's messages to a cloud provider.
    keyed = AgentSettings(_env_file=None, groq_api_key="k3y", groq_model="m")
    assert isinstance(build_llm(keyed, None), OllamaProvider)
    chain = AgentSettings(
        _env_file=None, llm_fallbacks="groq", groq_api_key="k3y", groq_model="m"
    )
    assert isinstance(build_llm(chain, None), FallbackProvider)
    assert "k3y" not in repr(chain)
