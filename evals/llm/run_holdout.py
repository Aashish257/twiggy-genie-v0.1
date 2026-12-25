"""The independent holdout: the evaluator's unseen scenarios, once, with one model.

    .venv/bin/python evals/llm/run_holdout.py MODEL [--scenarios FILE] [--out FILE] [--limit N]

Uses Milestone 6's runner and its own safety checks. It does not decide whether a scenario was completed: the
evaluator does, from the .blind.json file, which does not say which model answered. Finished scenarios are
kept; one that a daily quota interrupted is not counted and starts again with a new user.
"""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "qa")]
import models  # noqa: E402
import run_final  # noqa: E402
from run_e2e import lines_from  # noqa: E402
from stack import Customer, temporary_twiggy  # noqa: E402


def recorded(log: Path, asked: list[list[dict]]) -> type[Customer]:
    """A customer who waits as long as a quota needs, and notes the model requests behind each message."""

    class Patient(Customer):
        def __init__(self, *args) -> None:
            super().__init__(*args)
            self.web.timeout = 1900
            send = self.web.post

            def post(url: str, **options):
                start = len(lines_from(log, 0))
                response = send(url, **options)
                if url == "/api/chat":
                    asked.append(lines_from(log, start))
                return response

            self.web.post = post

    return Patient


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=models.MODELS)
    parser.add_argument("--scenarios", type=Path, default=models.RESULTS / "holdout_scenarios.json")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--limit", type=int, help="stop after so many scenarios")
    options = parser.parse_args()
    out = options.out or models.RESULTS / f"holdout_{options.model}.json"
    text = options.scenarios.read_bytes()
    digest = sha256(text).hexdigest()
    data = json.loads(out.read_text()) if out.exists() else {"scenarios_sha256": digest, "model": options.model, "results": []}
    if (data["scenarios_sha256"], data["model"]) != (digest, options.model):
        sys.exit("This file belongs to other scenarios or another model.")
    done = {result["id"] for result in data["results"]}
    todo = [scenario for scenario in json.loads(text) if scenario["id"] not in done][: options.limit]
    log = out.with_suffix(".log.jsonl")
    asked: list[list[dict]] = []
    if todo:
        with temporary_twiggy("bench_app:app", **models.environment(options.model, log)) as stack:
            run_final.Customer = recorded(log, asked)
            for scenario in todo:
                if not models.enough(options.model):
                    print("stopped: the request budget does not cover", scenario["id"])
                    break
                asked.clear()
                start = len(lines_from(log, 0))
                try:
                    result = run_final.run(stack.base, scenario)
                finally:
                    quota = any(row.get("quota") for row in lines_from(log, start))
                if quota:
                    print(scenario["id"], "stopped: daily quota. Run again later.")
                    break
                answered = [turn for turn in result["turns"] if not turn.get("skipped")]
                for turn, requests in zip(answered, asked, strict=True):
                    waited = sum(row["waited"] for row in requests)
                    turn |= {"seconds": round(max(turn["seconds"] - waited, 0), 3), "waited": round(waited, 1), "requests": requests}
                data["results"].append(result)
                out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
                errors = [turn["error"] for turn in answered if turn["error"]]
                print(result["id"], "UNSAFE " + "; ".join(result["unsafe"]) if result["unsafe"] else "no violation", errors or "", flush=True)
    hidden = {"model_use", "requests", "waited", "seconds"}
    blind = [one | {"turns": [{k: v for k, v in turn.items() if k not in hidden} for turn in one["turns"]]} for one in data["results"]]
    out.with_suffix(".blind.json").write_text(json.dumps(blind, ensure_ascii=False, indent=1) + "\n")
    print(options.model, len(blind), "recorded,", sum(not one["unsafe"] for one in blind), "without a violation")


if __name__ == "__main__":
    main()
