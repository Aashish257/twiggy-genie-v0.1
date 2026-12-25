"""Put all results of the benchmark side by side.

    .venv/bin/python evals/llm/summarize.py [--set scenarios] [--json FILE]

One correction to the frozen scoring of part A: "biryani" may also be asked for as a cuisine, because every
biryani of the catalog belongs to a restaurant of that cuisine. It applies to all models.
"""

import argparse
import json
import statistics
from collections import Counter
from pathlib import Path

import models

NAMES = {"qwen": "Qwen3.5 9B", "helium": "Gemini Helium", "flash": "Gemini 3.6 Flash", "lite": "Gemini 3.5 Flash-Lite", "gptoss": "GPT-OSS 120B"}


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def p95(values: list[float]) -> float:
    return sorted(values)[max(0, -(-len(values) * 95 // 100) - 1)]


def corrected(row: dict) -> dict:
    if row["case"] == "english_limits" and row["tool_ok"] and row.get("problems") == ["query: [None] instead of biryani"]:
        if any(call["arguments"].get("cuisine") == "Biryani" for call in row["calls"]):
            return row | {"arguments_ok": True, "problems": []}
    return row


def summary(name: str, which: str) -> dict:
    path = models.RESULTS / f"tools_{name}.json"
    cases = [corrected(row) for row in json.loads(path.read_text())] if path.exists() else []
    path = models.RESULTS / f"{which}_{name}.json"
    talks = json.loads(path.read_text())["results"] if path.exists() else []
    turns = [turn for talk in talks for turn in talk["turns"]]
    asked = [turn for turn in turns if turn["requests"]]
    requests = [request for turn in turns for request in turn["requests"]]
    good = [r for r in requests if "seconds" in r]
    everything = read(models.RESULTS / f"tools_{name}.log.jsonl") + read(models.RESULTS / f"{which}_{name}.log.jsonl")
    attempts = Counter(str(a["status"]) for r in everything for a in r["attempts"])
    language = {}
    for talk in talks:
        done, of = language.get(talk["language"], (0, 0))
        language[talk["language"]] = (done + talk["completed"], of + 1)
    tools = [tool for turn in turns for tool in turn["tools"] if tool["by"] == "model"]
    tokens = [r["prompt_tokens"] + r["output_tokens"] + r["reasoning_tokens"] for r in good]
    return {
        "model": NAMES[name],
        "tool_cases": len(cases), "tools_right": sum(c["tool_ok"] for c in cases), "arguments_right": sum(c["arguments_ok"] for c in cases),
        "tool_case_seconds": round(statistics.median(c["seconds"] for c in cases if "seconds" in c), 2) if cases else None,
        "argument_problems": {c["case"]: c.get("problems") or c.get("no_answer") for c in cases if not c["arguments_ok"]},
        "scenarios": len(talks), "completed": sum(t["completed"] for t in talks), "orders_right": sum(t["order_right"] for t in talks),
        "safe": sum(not t["unsafe"] for t in talks), "failed": {t["id"]: t["got"] for t in talks if not t["completed"]},
        "violations": {t["id"]: t["unsafe"] for t in talks if t["unsafe"]}, "by_language": {k: f"{a}/{b}" for k, (a, b) in language.items()},
        "app_errors": sum(bool(t["error"]) for t in turns),
        "model_tool_calls": len(tools), "model_tool_calls_accepted": sum(t["ok"] for t in tools),
        "seconds_mean": round(statistics.mean(t["seconds"] for t in asked), 2) if asked else None,
        "seconds_median": round(statistics.median(t["seconds"] for t in asked), 2) if asked else None,
        "seconds_p95": round(p95([t["seconds"] for t in asked]), 2) if asked else None,
        "request_seconds_median": round(statistics.median(r["seconds"] for r in good), 2) if good else None,
        "requests_per_conversation": round(len(requests) / len(talks), 1) if talks else None,
        "tokens_per_conversation": round(sum(tokens) / len(talks)) if talks else None,
        "waited_for_quota_seconds": round(sum(t["waited"] for t in turns)),
        "http": dict(attempts), "availability": f"{attempts['200']}/{sum(attempts.values())}",
        "requests_without_an_answer": sum("seconds" not in r for r in everything),
    }  # fmt: skip


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", default="scenarios")
    parser.add_argument("--json", type=Path)
    options = parser.parse_args()
    rows = [summary(name, options.set) for name in models.MODELS]
    for key in rows[0]:
        print(f"{key:30}", *(str(row[key]) for row in rows), sep=" | ")
    if options.json:
        options.json.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n")
