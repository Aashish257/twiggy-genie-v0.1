"""Finish the holdout with GPT-OSS on Groq's free plan.

    .venv/bin/python evals/llm/finish_holdout.py [--once]

Groq allows 100 requests a day and gives one back every 14 minutes and 24 seconds. This program records one
conversation whenever the allowance covers a whole one, and waits in between. Stop it at any time: finished
conversations are kept, and the next start goes on from there. With --once it stops instead of waiting.

It runs the code that was frozen for the holdout (results_7/holdout_code), not the current app, so that both
models are measured on the same code.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "evals" / "llm" / "results_7"
OUT = RESULTS / "holdout_gptoss.json"
NEEDED, ALLOWED, SECONDS_EACH = 16, 95, 864


def allowance() -> float:
    left, last = float(ALLOWED), None
    for row in map(json.loads, (RESULTS / "requests.jsonl").read_text().splitlines()):
        if row["model"] != "openai/gpt-oss-120b":
            continue
        at = datetime.fromisoformat(row["at"])
        if last:
            left = min(ALLOWED, left + (at - last).total_seconds() / SECONDS_EACH)
        left, last = left - 1, at
    return min(ALLOWED, left + (datetime.now(UTC) - last).total_seconds() / SECONDS_EACH) if last else left


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    options = parser.parse_args()
    settings = {key: value for key, value in dotenv_values(ROOT / ".env").items() if value is not None}
    # The daily limit is kept here, so the recorder's own cap is lifted.
    environment = settings | os.environ | {"TWIGGY_APP_DIR": str(RESULTS / "holdout_code" / "backend"), "BENCH_GROQ_RPD": "200"}
    while (recorded := len(json.loads(OUT.read_text())["results"]) if OUT.exists() else 0) < 20:
        if (left := allowance()) < NEEDED:
            minutes = round((NEEDED - left) * SECONDS_EACH / 60)
            print(f"{recorded} of 20 recorded. The free allowance covers the next one in about {minutes} minutes.", flush=True)
            if options.once:
                return
            time.sleep(minutes * 60 + 30)
            continue
        command = [sys.executable, "evals/llm/run_holdout.py", "gptoss", "--limit", "1"]
        done = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True, text=True)
        print(done.stdout.strip(), flush=True)
        if done.returncode or "stopped" in done.stdout:
            sys.exit("Stopped after a problem. Start it again later.\n" + done.stderr[-800:])
    print("All 20 are recorded. The evaluator can judge results_7/holdout_gptoss.blind.json.")


if __name__ == "__main__":
    main()
