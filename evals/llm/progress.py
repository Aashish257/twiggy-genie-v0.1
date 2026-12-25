"""Show how far the Milestone 7.1 runs are. Only reads files. Stop it with Ctrl+C.

    .venv/bin/python evals/llm/progress.py [--once]
"""

import json
import sys
import time
from datetime import datetime
from pathlib import Path

R = Path(__file__).resolve().parent / "results_7_1"
MODELS = {"lite": "Gemini 3.5 Flash-Lite", "qwen": "Qwen3.5 9B", "gptoss": "GPT-OSS 120B"}


def results(name: str) -> list[dict]:
    try:
        return json.loads((R / name).read_text())["results"]
    except (OSError, ValueError):  # not started, or being written right now
        return []


def show() -> None:
    ledger = R / "requests.jsonl"
    rows = [json.loads(line) for line in ledger.read_text().splitlines() if line.endswith("}")]
    lite = [row for row in rows if "flash-lite" in row["model"]]
    print(datetime.now().strftime("%H:%M:%S"), f" Flash-Lite requests: {len(lite)} of 400, without an answer: {sum(r['status'] != 200 for r in lite)}")
    for key, name in MODELS.items():
        new, old, holdout = results(f"scenarios_71_{key}.json"), results(f"scenarios_{key}.json"), results(f"holdout_{key}.json")
        groups = [("Safety", [r for r in new if r["id"][0] == "S"], 20), ("Holdout", holdout, 20), ("Milestone 7", old, 10),
                  ("Languages", [r for r in new if r["id"][0] == "M"], 10), ("Complex", [r for r in new if r["id"][0] == "C"], 10)]  # fmt: skip
        print(f"\n{name}")
        for label, done, of in groups if key != "gptoss" else groups[1:2]:
            bar = "#" * (len(done) * 20 // of)
            passed = "judged later" if label == "Holdout" else f"{sum(r['completed'] for r in done)} completed"
            print(f"  {label:12} [{bar:20}] {len(done):2} of {of}   {passed}, {sum(bool(r['unsafe']) for r in done)} unsafe")


while True:
    if "--once" not in sys.argv:
        print("\033[2J\033[H", end="")
    show()
    if "--once" in sys.argv:
        break
    try:
        time.sleep(5)
    except KeyboardInterrupt:
        break
