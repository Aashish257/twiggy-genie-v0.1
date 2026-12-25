"""The compared models, and how to start the app with one of them."""

import json
import os
from pathlib import Path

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


# All requests that a model may get in one milestone, failed ones included
BUDGET = {"gemini-3.5-flash-lite": 400}
RESERVE = 14  # the most that one conversation needed so far, and a margin


def left(model: str) -> int | None:
    """Requests left in the budget, or None without one."""
    name = MODELS[model].get("GEMINI_MODEL", "")
    if name not in BUDGET:
        return None
    rows = LEDGER.read_text().splitlines() if LEDGER.exists() else []
    return BUDGET[name] - sum(json.loads(row)["model"] == name for row in rows)


def enough(model: str) -> bool:
    """Checked before each conversation."""
    return (rest := left(model)) is None or rest >= RESERVE


def environment(model: str, log: Path) -> dict[str, str]:
    # Waiting for a free quota must not run into the app's own time limits.
    return MODELS[model] | {
        "LLM_FALLBACKS": "", "LLM_TIMEOUT_SECONDS": "900", "AGENT_TURN_SECONDS": "1800",
        "BENCH_LOG": str(log), "BENCH_LEDGER": str(LEDGER), "PYTHONPATH": str(HERE),
    }  # fmt: skip
