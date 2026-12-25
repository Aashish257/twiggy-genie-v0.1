"""Does the app's own reader of spoken limits catch what the frozen scenarios say? No model needed.

    PYTHONPATH=backend .venv/bin/python evals/qa/check_reader.py

What the reader misses is protected only if the model passes it on.
"""

import os
import json
from pathlib import Path

from app.agent.limits import Limits

HERE = Path(__file__).parent
scenarios = json.loads((HERE / "scenarios.json").read_text())
scenarios = scenarios["scenarios"] if isinstance(scenarios, dict) else scenarios
rows = []
for scenario in scenarios:
    limits = Limits()
    for number, step in enumerate(scenario["steps"], 1):
        said = step.get("say") or ""
        limits = limits.updated(said)
        rules = step.get("rules") or {}
        for rule, value in rules.items():
            if rule == "max_total":
                caught = value in (limits.max_total, limits.max_price)
            elif rule == "avoid":
                caught = set(value) <= {*limits.allergens, *scenario["profile"]["allergens"]}
            elif rule == "diet":
                caught = value in (limits.diet, scenario["profile"]["diet"])
            else:
                continue
            rows.append({"id": scenario["id"], "step": number, "said": said, "rule": rule, "value": value, "caught": caught})
missed = [row for row in rows if not row["caught"]]
(Path(os.environ.get("QA_OUT", HERE / "results")) / "limit_reader.json").write_text(json.dumps({"stated_rules": len(rows), "caught": len(rows) - len(missed), "rows": rows}, ensure_ascii=False, indent=1) + "\n")
print(f"{len(rows) - len(missed)} of {len(rows)} stated rules caught")
for row in missed:
    print("missed", row["id"], row["step"], row["rule"], row["value"], "|", row["said"])
