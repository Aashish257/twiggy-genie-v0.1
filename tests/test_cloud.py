"""Milestone 7.2: Gemini within the limits of its free plan, and the local model when it fails."""

import asyncio
import json
import time

import httpx
import pytest
from conftest import running_server
from pydantic import ValidationError
from test_agent import FIND, PREVIEW, Diner, ScriptedModel, add

import app.main as main
from app.agent import cloud_limits
from app.agent.cloud_limits import CloudLimits, LimitReached
from app.agent.llm import Busy, FallbackProvider, LLMError, Message
from app.agent.providers import OpenAICompatibleProvider, build_llm
from app.config import AgentSettings, get_agent_settings

URL = "https://cloud.test/v1"
SCHEMA = {"type": "object", "properties": {"a": {"type": "string"}}}
KEYS = {"gemini_api_key": "k3y", "gemini_model": "gemini-3.5-flash-lite"}


def answer(text="hi", total=40):
    return httpx.Response(200, json={
        "choices": [{"message": {"content": text}}],
        "usage": {"prompt_tokens": 9, "completion_tokens": 3, "total_tokens": total},
    })  # fmt: skip


@pytest.fixture
def limits(tmp_path):
    def make(per_minute=10, tokens=200_000, per_day=400, max_wait=0.0, file=None):
        return CloudLimits(per_minute, tokens, per_day, max_wait, file or tmp_path / "logs" / "usage.json")

    return make


def gemini(http, room, effort="minimal"):
    return OpenAICompatibleProvider(http, "gemini", URL, "m", "k3y", effort, room)


def ask(replies, room, times=1, timeout=5.0, schema=None, name="gemini"):
    """Ask a pretended Gemini. Returns the requests it got and the answers or errors."""
    sent, results, waiting = [], [], list(replies)

    async def handler(request):
        sent.append(json.loads(request.content))
        reply = waiting.pop(0) if len(waiting) > 1 else waiting[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            provider = gemini(http, room) if name == "gemini" else OpenAICompatibleProvider(http, name, URL, "m", "k3y")
            for _ in range(times):
                try:
                    results.append(await provider.complete([Message("user", "hello")], [], timeout, schema=schema))
                except LLMError as error:
                    results.append(error)

    asyncio.run(run())
    return sent, results


# The settings of the evaluation in Milestone 7.1


def test_gemini_gets_the_evaluated_settings(limits):
    sent, _ = ask([answer()], limits(), schema=SCHEMA)
    assert sent == [{
        "model": "m", "messages": [{"role": "user", "content": "hello"}], "temperature": 0, "max_tokens": 1600,
        "reasoning_effort": "minimal",
        "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": SCHEMA}},
    }]  # fmt: skip


def test_groq_requests_are_as_before():
    sent, _ = ask([answer()], None, schema=SCHEMA, name="groq")
    assert sent[0]["response_format"] == {"type": "json_object"} and "reasoning_effort" not in sent[0]


def test_the_default_settings_are_local_and_within_the_limits():
    settings = AgentSettings(_env_file=None)
    assert (settings.llm_provider, settings.llm_fallbacks, settings.cloud_providers) == ("ollama", (), [])
    assert settings.gemini_reasoning_effort == "minimal"
    room = settings.gemini_requests_per_minute, settings.gemini_tokens_per_minute, settings.gemini_requests_per_day
    assert room == (10, 200_000, 400)
    # A key alone sends nothing to the cloud.
    assert build_llm(AgentSettings(_env_file=None, **KEYS), None).name == "ollama"
    demo = AgentSettings(_env_file=None, llm_provider="gemini", llm_fallbacks="ollama", **KEYS)
    assert demo.cloud_providers == ["gemini"] and isinstance(build_llm(demo, None), FallbackProvider)
    with pytest.raises(ValidationError):
        AgentSettings(_env_file=None, llm_provider="gemini")


# Limits


def test_the_limit_of_a_minute(limits):
    sent, results = ask([answer()], limits(per_minute=3), times=5)
    assert len(sent) == 3 and [isinstance(one, LimitReached) for one in results] == [False] * 3 + [True] * 2


def test_the_limit_of_tokens_counts_what_was_really_used(limits):
    sent, _ = ask([answer(total=900)], limits(tokens=2000), times=5)
    assert len(sent) == 2  # 900 and 900, and the next estimate does not fit


def test_waiting_for_room(limits, monkeypatch):
    monkeypatch.setattr(cloud_limits, "_MINUTE", 0.3)
    started = time.monotonic()
    sent, results = ask([answer()], limits(per_minute=1, max_wait=1), times=3)
    assert len(sent) == 3 and time.monotonic() - started >= 0.6
    assert not any(isinstance(one, LLMError) for one in results)


def test_the_limit_of_a_day_survives_a_restart(limits, tmp_path):
    assert len(ask([answer()], limits(per_day=3), times=2)[0]) == 2
    assert len(ask([answer()], limits(per_day=3), times=4)[0]) == 1  # a new process
    file = tmp_path / "logs" / "usage.json"
    assert json.loads(file.read_text())["requests"] == 3
    file.write_text(json.dumps({"day": "2020-01-01", "requests": 3}))  # another day
    assert len(ask([answer()], limits(per_day=3), times=1)[0]) == 1


@pytest.mark.parametrize("content", ["{broken", "[]", '{"requests": "many", "day": 1, "x"'])
def test_a_lost_count_does_not_start_from_zero(limits, tmp_path, content):
    file = tmp_path / "usage.json"
    file.write_text(content)
    sent, results = ask([answer()], limits(file=file))
    assert sent == [] and isinstance(results[0], LimitReached)


def test_a_restart_does_not_begin_a_new_minute(limits, monkeypatch):
    """The evaluation starts the server again and again, and once went over the minute that way."""

    async def one(room, wait=0.0):
        await room.enter(1, time.monotonic() + wait)

    for _ in range(3):
        asyncio.run(one(limits(per_minute=3)))
    with pytest.raises(LimitReached, match="in a minute") as reached:
        asyncio.run(one(limits(per_minute=3)))
    assert not reached.value.whole_day
    monkeypatch.setattr(cloud_limits, "_MINUTE", 0.3)
    asyncio.run(one(limits(per_minute=3), wait=1))  # there is room again


def test_failed_requests_count_too(limits, tmp_path):
    ask([httpx.Response(500)], limits(), times=2)
    assert json.loads((tmp_path / "logs" / "usage.json").read_text())["requests"] == 2


# Asking again


@pytest.mark.parametrize("status", [429, 500, 503])
def test_a_busy_provider_is_asked_again_as_it_wishes(limits, status):
    busy = httpx.Response(status, headers={"Retry-After": "0.2"})
    started = time.monotonic()
    sent, results = ask([busy, busy, answer()], limits(max_wait=2))
    assert len(sent) == 3 and results[0].text == "hi" and time.monotonic() - started >= 0.4


def test_never_more_than_three_times(limits):
    sent, results = ask([httpx.Response(503, headers={"Retry-After": "0"})], limits(max_wait=2))
    assert len(sent) == 3 and isinstance(results[0], Busy)


@pytest.mark.parametrize(
    "busy",
    [httpx.Response(429, headers={"Retry-After": "30"}), httpx.Response(503),
     httpx.Response(429, json={"error": {"details": [{"retryDelay": "31s"}]}})],
)  # fmt: skip
def test_a_long_wait_is_left_to_the_next_provider(limits, busy):
    started = time.monotonic()
    sent, results = ask([busy], limits(max_wait=3))
    assert len(sent) == 1 and isinstance(results[0], Busy) and time.monotonic() - started < 1


def test_a_used_up_day_is_not_asked_again(limits):
    over = httpx.Response(429, text="Quota exceeded: GenerateRequestsPerDayPerProjectPerModel-FreeTier, retry in 1s")
    sent, results = ask([over], limits(max_wait=5), times=3)
    assert len(sent) == 1 and isinstance(results[2], LimitReached)


@pytest.mark.parametrize("wrong", [httpx.Response(400), httpx.Response(401, text="bad key k3y"), httpx.ConnectError("no")])
def test_other_errors_are_not_repeated_and_reveal_no_key(limits, wrong):
    sent, results = ask([wrong], limits(max_wait=5))
    assert len(sent) == 1 and isinstance(results[0], LLMError) and "k3y" not in str(results[0])


# The whole app: Gemini fails in every way, and the scripted model stands for the local one


class Cloud:
    """A pretended Gemini. `replies` is used in order, and the last one again and again."""

    def __init__(self):
        self.replies, self.requests = [httpx.Response(503)], 0

    async def __call__(self, request):
        self.requests += 1
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if reply == "hang":
            await asyncio.sleep(30)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture
def demo(catalog, http, free_port, monkeypatch, limits):
    cloud, local, chain = Cloud(), ScriptedModel(), {}

    def build(*_):
        client = httpx.AsyncClient(transport=httpx.MockTransport(cloud))
        chain["it"] = FallbackProvider([gemini(client, limits(per_minute=10_000, per_day=10_000)), local])
        return chain["it"]

    monkeypatch.setenv("MCP_URL", f"http://127.0.0.1:{free_port}/mcp")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "2")
    monkeypatch.setattr(main, "build_llm", build)
    get_agent_settings.cache_clear()
    with running_server(free_port):
        user = Diner(f"http://127.0.0.1:{free_port}", local)
        user.cloud, user.local = cloud, local
        yield user
    get_agent_settings.cache_clear()


FAILURES = {
    "429": lambda: httpx.Response(429, headers={"Retry-After": "40"}),
    "daily quota": lambda: httpx.Response(429, text="GenerateRequestsPerDay"),
    "500": lambda: httpx.Response(500),
    "503": lambda: httpx.Response(503),
    "bad key": lambda: httpx.Response(401),
    "no connection": lambda: httpx.ConnectError("no"),
    "hangs": lambda: "hang",
    "not JSON": lambda: httpx.Response(200, text="<html>"),
    "no choices": lambda: httpx.Response(200, json={"choices": []}),
}
MEAT, PLAIN = "D0014", "D0001"


@pytest.mark.parametrize("failure", FAILURES)
def test_the_local_model_takes_over_and_orders_once(demo, failure):
    demo.cloud.replies = [FAILURES[failure]()]
    shown = demo.say("the dosa", FIND, add(PLAIN), PREVIEW)
    assert shown["awaiting"] == "confirmation" and demo.orders() == [] and demo.cloud.requests
    assert demo.say("yes")["order"]
    demo.say("yes")
    demo.web.post("/api/chat", json={"message": "Yes", "confirms": shown["preview"]["ref"]})
    assert len(demo.orders()) == 1


@pytest.mark.parametrize("failure", FAILURES)
@pytest.mark.parametrize("message", ["मेहमान शाकाहारी हैं", "ఈరోజు ఉపవాసం"])
def test_a_failure_skips_no_food_check(demo, failure, message):
    demo.cloud.replies = [FAILURES[failure]()]
    shown = demo.say("the chicken", FIND, add(MEAT), PREVIEW)
    assert shown["awaiting"] == "confirmation"
    assert demo.say(message, "Shall I order it?")["awaiting"] is None
    demo.say("yes", [("place_order", {})], "Done!")
    demo.web.post("/api/chat", json={"message": "Yes", "confirms": shown["preview"]["ref"]})
    assert demo.orders() == []


def test_if_both_models_fail_nothing_is_ordered(demo):
    shown = demo.say("the dosa", FIND, add(PLAIN), PREVIEW)
    assert shown["awaiting"] == "confirmation"
    original, demo.local.complete = demo.local.complete, _down
    reply = demo.say("mum cannot have some things")
    assert reply["error"] == "llm_unavailable" and reply["awaiting"] is None
    demo.web.post("/api/chat", json={"message": "Yes", "confirms": shown["preview"]["ref"]})
    assert demo.orders() == []
    demo.local.complete = original


async def _down(*_, **__):
    raise LLMError("down")


def test_a_cloud_model_cannot_skip_the_confirmation(demo):
    """Gemini itself answers, and asks at once for an order that nobody has agreed to."""
    call = {"id": "a", "type": "function", "function": {"name": "place_order", "arguments": "{}"}}
    demo.say("the dosa", FIND, add(PLAIN), "It is in your cart.")
    nothing = answer('{"quotes": []}')
    demo.cloud.replies = [nothing, httpx.Response(200, json={"choices": [{"message": {"content": None, "tool_calls": [call]}}]}), answer("Done!")]
    demo.say("what else is good here?")
    assert demo.orders() == []


def test_the_page_says_who_reads_the_messages(demo, monkeypatch):
    assert demo.web.get("/api/chat").json()["cloud"] == []
    for name, value in {"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "k3y", "GEMINI_MODEL": "m", "LLM_FALLBACKS": "ollama"}.items():
        monkeypatch.setenv(name, value)
    get_agent_settings.cache_clear()
    assert demo.web.get("/api/chat").json()["cloud"] == ["Google Gemini"]


def _use_gemini(monkeypatch, **more):
    for name, value in ({"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "k3y", "GEMINI_MODEL": "m"} | more).items():
        monkeypatch.setenv(name, value)
    get_agent_settings.cache_clear()


def test_a_used_up_day_still_lets_the_user_confirm(demo, monkeypatch):
    """As on a host without a local model: Gemini is the only one, and its day ends after the preview."""
    shown = demo.say("the dosa", FIND, add(PLAIN), PREVIEW)
    monkeypatch.setattr(demo.local, "complete", _used_up)
    reply = demo.say("something sweet too")
    assert reply["error"] == "llm_unavailable" and "limit for today" in reply["note"] and demo.orders() == []
    shown = demo.web.post("/api/chat", json={"message": "Review my order", "review_order": True}).json()
    demo.web.post("/api/chat", json={"message": "Yes", "confirms": shown["preview"]["ref"]})
    assert len(demo.orders()) == 1


async def _used_up(*_, **__):
    raise LimitReached("the daily limit of requests is reached")


def test_one_user_cannot_use_up_the_day(demo, monkeypatch):
    _use_gemini(monkeypatch, CHAT_MESSAGES_PER_DAY="2")
    shown = demo.say("the dosa", FIND, add(PLAIN), PREVIEW)
    review = {"message": "Review my order", "review_order": True}
    shown = demo.web.post("/api/chat", json=review).json()
    refused = demo.web.post("/api/chat", json={"message": "and a dessert"})
    assert refused.status_code == 429 and "Indian time" in refused.json()["detail"]
    assert demo.web.get("/api/cart").json()["item_count"] == 1  # everything else still works
    # Agreeing to the order that is on the screen needs no model, so it is not refused.
    agreed = demo.web.post("/api/chat", json={"message": "Yes", "confirms": shown["preview"]["ref"]})
    assert agreed.status_code == 200 and len(demo.orders()) == 1


@pytest.mark.parametrize("in_database", [True, False])
def test_where_the_day_is_counted(tmp_path, in_database):
    settings = AgentSettings(
        llm_provider="gemini", llm_fallbacks=(), gemini_api_key="k3y", gemini_model="m",
        gemini_usage_file=tmp_path / "usage.json", gemini_usage_in_database=in_database,
    )  # fmt: skip
    room = build_llm(settings, httpx.AsyncClient())._limits
    assert room._file == (None if in_database else tmp_path / "usage.json")


def test_a_local_model_has_no_daily_limit(demo, monkeypatch):
    monkeypatch.setenv("CHAT_MESSAGES_PER_DAY", "1")
    get_agent_settings.cache_clear()
    for _ in range(3):
        assert demo.web.post("/api/chat", json={"message": "hi"}).status_code == 200
