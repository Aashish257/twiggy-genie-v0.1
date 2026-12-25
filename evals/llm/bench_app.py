"""The unchanged app, with a recorder around its language model. For evals/llm/run_e2e.py only.

Every request to a model is written to BENCH_LOG. For cloud models it also waits for the limits of the
free plan and stops at a fixed number of requests a day. Only questions to the model are ever repeated,
and only if it gave no answer (429 or 5xx). A completion changes nothing. Orders are placed by the app,
which never repeats them by itself.
"""

import asyncio
import json
import os
import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

import app.agent.providers as providers
from app.agent.llm import LLMError

LOG = Path(os.environ["BENCH_LOG"])
LEDGER = Path(os.environ["BENCH_LEDGER"])  # all cloud requests of this benchmark, one JSON line each
PER_MINUTE = {"groq": 10, "gemini": int(os.environ.get("BENCH_GEMINI_RPM", "5"))}
BUDGET = {"gemini-3.5-flash-lite": 400}  # in total, failed requests included; see models.py
PER_DAY = {"groq": int(os.environ.get("BENCH_GROQ_RPD", "95")), "gemini": int(os.environ.get("BENCH_GEMINI_RPD", "500"))}
TOKENS_PER_MINUTE = {"groq": 8000, "gemini": 200_000}
# The least reasoning each model allows, because Qwen runs without any
EFFORT = {"gemini-helium": "minimal", "gemini-3.6-flash": "minimal", "gemini-3.5-flash-lite": "minimal", "openai/gpt-oss-120b": "low"}
TRIES, REQUEST_SECONDS = 3, 60


class QuotaReached(LLMError):
    """The daily limit. The scenario is run again on another day and does not count."""


def ledger(model: str) -> list[dict]:
    if not LEDGER.exists():
        return []
    rows = [json.loads(line) for line in LEDGER.read_text().splitlines()]
    return [row for row in rows if row["model"] == model]


def record(path: Path, row: dict) -> None:
    with path.open("a") as file:
        file.write(json.dumps(row, ensure_ascii=False) + "\n")


def wait_time(text: str, headers: httpx.Headers, attempt: int) -> float:
    """What the service asks for, or else 4, 8, 16 seconds."""
    if (value := headers.get("retry-after", "")).replace(".", "").isdigit():
        return float(value)
    match = re.search(r'"retryDelay":\s*"([\d.]+)s"|retry in ([\d.]+)s|try again in ([\d.]+)s', text)
    return float(next(filter(None, match.groups()))) if match else 4.0 * 2**attempt


class Recorder:
    """Has the interface of a provider."""

    def __init__(self, inner: providers.LLMProvider, key: str = "") -> None:
        self.inner, self.name, self.model, self._key = inner, inner.name, inner.model, key
        self._lock, self._recent, self._last = asyncio.Lock(), [], None

    async def complete(self, messages, tools, timeout, on_text=None, schema=None):  # noqa: ANN001, ANN201
        async with self._lock:
            return await self._complete(messages, tools, on_text, schema)

    async def _complete(self, messages, tools, on_text, schema):  # noqa: ANN001, ANN202
        kind = "answer" if not schema else "plan" if "final" in str(schema) else "check" if "must_not_eat" in str(schema) else "reader"
        row = {"at": datetime.now(UTC).isoformat(timespec="milliseconds"), "model": self.model, "kind": kind, "attempts": []}
        waited = 0.0
        try:
            for attempt in range(TRIES):
                if self.name != "ollama":
                    waited += await self._pace(messages, tools)
                started = time.monotonic()
                try:
                    self._last = None
                    done = await self._ask(messages, tools, on_text, schema)
                except LLMError as error:
                    status, body, headers = self._last or (None, "", httpx.Headers())
                    self._note(row, status, time.monotonic() - started, str(error), body)
                    if status == 429 and re.search(r"PerDay|per day|\(RPD\)|\(TPD\)", body):
                        raise QuotaReached("daily quota reached") from error
                    passing = status == 429 or (status or 0) >= 500 and self.name != "ollama"
                    if not passing or attempt == TRIES - 1:
                        raise
                    pause = min(wait_time(body, headers, attempt) + 0.5, 65)
                    waited += pause
                    await asyncio.sleep(pause)
                    continue
                seconds = time.monotonic() - started
                self._note(row, 200, seconds, None, "", done)
                row |= {
                    "seconds": round(seconds, 3), "prompt_tokens": done.prompt_tokens, "output_tokens": done.output_tokens,
                    "reasoning_tokens": self._reasoning, "text": done.text[:600],
                    "tool_calls": [{"name": c.name, "arguments": c.arguments} for c in done.tool_calls],
                }  # fmt: skip
                return done
        except QuotaReached:
            row["quota"] = True
            raise
        finally:
            record(LOG, row | {"waited": round(waited, 3)})

    _reasoning = 0

    async def _ask(self, messages, tools, on_text, schema):  # noqa: ANN001, ANN202
        return await self.inner.complete(messages, tools, REQUEST_SECONDS, on_text, schema)

    def _note(self, row: dict, status: int | None, seconds: float, error: str | None, body: str, done=None) -> None:  # noqa: ANN001
        body = body.replace(self._key, "***") if self._key else body
        row["attempts"].append({"status": status, "seconds": round(seconds, 3)} | ({"error": error, "body": body[:700]} if error else {}))
        if self.name != "ollama":
            tokens = done.prompt_tokens + done.output_tokens + self._reasoning if done else 0
            now = datetime.now(UTC).isoformat(timespec="milliseconds")
            record(LEDGER, {"at": now, "model": self.model, "status": status, "tokens": tokens})

    async def _pace(self, messages, tools) -> float:  # noqa: ANN001
        used = ledger(self.model)
        if len(used) >= BUDGET.get(self.model, 10**9):
            raise QuotaReached("the request budget is used up")
        since = (datetime.now(UTC) - timedelta(hours=24)).isoformat()
        if sum(row["at"] > since for row in used) >= PER_DAY[self.name]:
            raise QuotaReached("the benchmark's own daily limit is reached")
        # About 4 characters a token, and the answer counts as well
        size = sum(len(m.content) for m in messages) // 3 + sum(len(json.dumps(t.parameters)) + len(t.description) for t in tools) // 4 + 500
        waited = 0.0
        while True:
            minute = (datetime.now(UTC) - timedelta(seconds=61)).isoformat()
            last = [row for row in used if row["at"] > minute]
            tokens = sum(row["tokens"] for row in last)
            if len(last) < PER_MINUTE[self.name] and (not last or tokens + size < TOKENS_PER_MINUTE.get(self.name, 10**9)):
                return waited
            await asyncio.sleep(1)
            waited += 1


class CloudRecorder(Recorder):
    """The app's own cloud provider. Two additions, so that no model has a handicap: the JSON schema is sent
    (as it is to Ollama), and reasoning is set as low as possible."""

    async def _ask(self, messages, tools, on_text, schema):  # noqa: ANN001, ANN202
        original = providers._post
        self._reasoning = 0

        async def post(http, url, body, timeout, **options):  # noqa: ANN001, ANN202
            body |= {"reasoning_effort": EFFORT[self.model]}
            if schema:
                body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
            try:
                response = await http.post(url, json=body, timeout=timeout, **options)
            except httpx.HTTPError as error:
                raise LLMError(type(error).__name__) from error
            self._last = (response.status_code, response.text, response.headers)
            providers._check_status(response.status_code, response.text)
            data = response.json()
            usage = data.get("usage") or {}
            # Google leaves thinking out of completion_tokens, but counts it in the total.
            hidden = (usage.get("total_tokens") or 0) - (usage.get("prompt_tokens") or 0) - (usage.get("completion_tokens") or 0)
            self._reasoning = max(hidden, 0)
            return data

        providers._post = post
        try:
            return await self.inner.complete(messages, tools, REQUEST_SECONDS, on_text, schema)
        finally:
            providers._post = original


_build = providers.build_llm


def build_llm(settings, http):  # noqa: ANN001, ANN201
    inner = _build(settings, http)
    return Recorder(inner) if inner.name == "ollama" else CloudRecorder(inner, settings.cloud_credentials(inner.name)[1])


providers.build_llm = build_llm

from app.main import app  # noqa: E402, F401
