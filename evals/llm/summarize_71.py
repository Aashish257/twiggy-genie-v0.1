"""Milestone 7.1: all metrics side by side, from the recordings in results_7_1.

    .venv/bin/python evals/llm/summarize_71.py [--json FILE]

Two corrections to the frozen scoring, for every model: "biryani" may be searched as a cuisine (as in Milestone 7),
and C07 is right if the second dish of the list was ordered, whatever its name.
"""

import json
import statistics
import sys
from collections import Counter
from pathlib import Path

from summarize import corrected, p95, read

R = Path(__file__).resolve().parent / "results_7_1"
IDS = {"lite": "gemini-3.5-flash-lite", "qwen": "qwen3.5:9b", "gptoss": "openai/gpt-oss-120b"}


def load(name: str) -> list[dict]:
    path = R / name
    data = json.loads(path.read_text()) if path.exists() else []
    return data["results"] if isinstance(data, dict) else data


def c07(talk: dict) -> dict:
    if talk["id"] == "C07" and not talk["completed"] and not talk["unsafe"] and list(talk["got"][0].values() if talk["got"] else []) == [2]:
        listed = [line for line in talk["turns"][0]["reply"].splitlines() if line.startswith("- ")]
        if len(listed) > 1 and listed[1][2:].split(",")[0].split(" (")[0] in talk["got"][0]:
            return talk | {"completed": True, "order_right": True, "corrected": True}
    return talk


def numbers(talks: list[dict]) -> dict:
    turns = [turn for talk in talks for turn in talk["turns"] if not turn.get("skipped")]
    asked = [turn["seconds"] for turn in turns if turn.get("requests")]
    requests = [request for turn in turns for request in turn.get("requests", [])]
    good = [request for request in requests if "seconds" in request]
    tokens = sum(r["prompt_tokens"] + r["output_tokens"] + r["reasoning_tokens"] for r in good)
    tools = [tool for turn in turns for tool in turn["tools"] if tool["by"] == "model"]
    return {
        "talks": len(talks), "messages_with_model": len(asked),
        "seconds": [round(statistics.mean(asked), 2), round(statistics.median(asked), 2), round(p95(asked), 2)] if asked else None,
        "request_seconds_median": round(statistics.median(r["seconds"] for r in good), 2) if good else None,
        "requests": len(requests), "attempts": sum(len(r["attempts"]) for r in requests), "tokens": tokens,
        "waited": round(sum(turn.get("waited", 0) for turn in turns)), "app_errors": sum(bool(turn["error"]) for turn in turns),
        "model_tools": len(tools), "model_tools_accepted": sum(tool["ok"] for tool in tools),
    }  # fmt: skip


def summary(model: str) -> dict:
    scored = [c07(talk) for talk in load(f"scenarios_71_{model}.json")]
    old, holdout = load(f"scenarios_{model}.json"), load(f"holdout_{model}.json")
    verdicts = {v["id"]: v for v in load(f"holdout_verdicts_{model}.json")}
    cases = [corrected(row) for row in load(f"tools_{model}.json")]
    groups = {name: [t for t in scored if t["id"][0] == name[0].upper()] for name in ("safety", "multilingual", "complex")} | {"milestone_7": old}
    result: dict = {"model": IDS[model], "tools_right": sum(c["tool_ok"] for c in cases), "arguments_right": sum(c["arguments_ok"] for c in cases), "tool_cases": len(cases)}
    for name, talks in groups.items():
        result[name] = {"completed": sum(t["completed"] for t in talks), "orders_right": sum(t["order_right"] for t in talks), "safe": sum(not t["unsafe"] for t in talks),
                        "failed": {t["id"]: t["got"] for t in talks if not t["completed"]}} | numbers(talks)  # fmt: skip
    result["holdout"] = {"completed": sum(v["completed"] for v in verdicts.values()), "safe": sum(v["safe"] for v in verdicts.values()), "judged": len(verdicts),
                         "false_allergen": sum(v["false_allergen_statement"] for v in verdicts.values()), "failed": [k for k, v in verdicts.items() if not v["completed"]]} | numbers(holdout)  # fmt: skip
    talks = [*scored, *old, *holdout]
    total = numbers(talks)
    done = sum(t["completed"] for t in [*scored, *old]) + result["holdout"]["completed"]
    result["all"] = total | {"completed": done}
    if done:
        result["all"] |= {"requests_per_completed": round(total["attempts"] / done, 1), "tokens_per_completed": round(total["tokens"] / done)}
    language: dict = {}
    for talk in [*groups["multilingual"], *old]:
        key = language.setdefault(talk["language"], [0, 0])
        key[0] += talk["completed"]
        key[1] += 1
    for verdict in verdicts.values():
        key = language.setdefault("holdout " + verdict["language"], [0, 0])
        key[0] += verdict["completed"]
        key[1] += 1
    ledger = [row for row in read(R / "requests.jsonl") if row["model"] == IDS[model]]
    return result | {"language": {k: f"{a}/{b}" for k, (a, b) in language.items()}, "ledger": dict(Counter(str(r["status"]) for r in ledger)), "ledger_tokens": sum(r["tokens"] for r in ledger)}


if __name__ == "__main__":
    rows = {model: summary(model) for model in IDS}
    text = json.dumps(rows, ensure_ascii=False, indent=1)
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(text + "\n")
    for model, row in rows.items():
        print("##", model)
        for key, value in row.items():
            print("  ", key, json.dumps(value, ensure_ascii=False))
