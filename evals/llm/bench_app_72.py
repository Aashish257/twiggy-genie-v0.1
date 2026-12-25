"""The unchanged app of Milestone 7.2, with a notebook beside its language model. For evals/llm only.

Unlike bench_app.py nothing is added to the requests: the schema, the reasoning setting, the limits and the
repeated tries are now the app's own. This only writes down each HTTP request and each question.
"""

import asyncio
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import app.agent.providers as providers
from app.agent.cloud_limits import LimitReached

LOG, LEDGER = Path(os.environ["BENCH_LOG"]), Path(os.environ["BENCH_LEDGER"])


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _add(path: Path, row: dict) -> None:
    with path.open("a") as file:
        file.write(json.dumps(row, ensure_ascii=False) + "\n")


_post = providers._post
_attempts: list[dict] = []


async def post(http, url, body, timeout, **options):  # noqa: ANN001, ANN201
    started, row = time.monotonic(), {"at": _now(), "model": body["model"], "status": 200, "tokens": 0}
    try:
        data = await _post(http, url, body, timeout, **options)
        usage = data.get("usage") or {}
        row["tokens"] = usage.get("total_tokens") or 0
        row["effort"], row["format"] = body.get("reasoning_effort"), (body.get("response_format") or {}).get("type")
        return data
    except Exception as error:
        row["status"], row["error"] = None, str(error)[:200]
        raise
    finally:
        row["seconds"] = round(time.monotonic() - started, 3)
        _attempts.append(row)
        if "ollama" not in url and "11434" not in url:
            _add(LEDGER, row)


providers._post = post


class Notebook:
    """Has the interface of a provider."""

    def __init__(self, inner: providers.LLMProvider) -> None:
        self.inner, self.name, self.model, self._one = inner, inner.name, inner.model, asyncio.Lock()

    async def complete(self, messages, tools, timeout, on_text=None, schema=None):  # noqa: ANN001, ANN201
        kind = "answer" if not schema else "plan" if "final" in str(schema) else "check" if "must_not_eat" in str(schema) else "reader"
        async with self._one:
            _attempts.clear()
            started, row = time.monotonic(), {"at": _now(), "model": self.model, "kind": kind}
            try:
                done = await self.inner.complete(messages, tools, timeout, on_text, schema)
                row |= {"answered_by": done.model, "prompt_tokens": done.prompt_tokens, "output_tokens": done.output_tokens, "text": done.text[:600],
                        "tool_calls": [{"name": c.name, "arguments": c.arguments} for c in done.tool_calls]}  # fmt: skip
                return done
            except LimitReached as error:
                row |= {"error": str(error), "quota": "minute" not in str(error)}
                raise
            except Exception as error:
                row["error"] = str(error)[:200]
                raise
            finally:
                total = time.monotonic() - started
                asked = sum(one["seconds"] for one in _attempts)
                row |= {"attempts": [*_attempts], "seconds": round(asked or total, 3), "waited": round(total - asked, 3) if asked else 0}
                _add(LOG, row)


_build = providers.build_llm
providers.build_llm = lambda settings, http: Notebook(_build(settings, http))

from app.main import app  # noqa: E402, F401
