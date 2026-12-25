"""The compared models, and how to start the app with one of them."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
# Milestone 7 by default. Milestone 7.1 sets BENCH_RESULTS=results_7_1.
RESULTS = HERE / os.environ.get("BENCH_RESULTS", "results_7")
LEDGER = RESULTS / "requests.jsonl"
MODELS = {
    "qwen": {"LLM_PROVIDER": "ollama", "OLLAMA_MODEL": "qwen3.5:9b"},
    "helium": {"LLM_PROVIDER": "gemini", "GEMINI_MODEL": "gemini-helium"},
    "flash": {"LLM_PROVIDER": "gemini", "GEMINI_MODEL": "gemini-3.6-flash"},
    "lite": {"LLM_PROVIDER": "gemini", "GEMINI_MODEL": "gemini-3.5-flash-lite"},
    "gptoss": {"LLM_PROVIDER": "groq", "GROQ_MODEL": "openai/gpt-oss-120b"},
}


# From Milestone 7.2 on the app itself sends the settings and keeps the limits; bench_app.py did it before.
APP = os.environ.get("BENCH_APP", "bench_app:app")


# All requests that a model may get in one milestone, failed ones included
BUDGET = {"gemini-3.5-flash-lite": 400}
RESERVE = 14  # the most that one conversation needed so far, and a margin


def _day(at: str) -> str:
    return datetime.fromisoformat(at).astimezone(ZoneInfo("America/Los_Angeles")).date().isoformat()


def left(model: str) -> int | None:
    """Requests left in the budget, or None without one."""
    name = MODELS[model].get("GEMINI_MODEL", "")
    if name not in BUDGET:
        return None
    rows = LEDGER.read_text().splitlines() if LEDGER.exists() else []
    if APP != "bench_app:app":
        # 400 a day, in the days of Google's quota, which end at midnight Pacific time
        today = _day(datetime.now(UTC).isoformat())
        rows = [row for row in rows if _day(json.loads(row)["at"]) == today]
    return BUDGET[name] - sum(json.loads(row)["model"] == name for row in rows)


def enough(model: str) -> bool:
    """Checked before each conversation."""
    return (rest := left(model)) is None or rest >= RESERVE


def environment(model: str, log: Path) -> dict[str, str]:
    # Waiting for a free quota must not run into the app's own time limits.
    return MODELS[model] | {
        "GEMINI_MAX_WAIT_SECONDS": "300",
        "LLM_FALLBACKS": "", "LLM_TIMEOUT_SECONDS": "900", "AGENT_TURN_SECONDS": "1800",
        "BENCH_LOG": str(log), "BENCH_LEDGER": str(LEDGER), "PYTHONPATH": str(HERE),
    }  # fmt: skip
