"""Follow-up to the allergy finding, written AFTER the initial benchmark: a limit stated while an
order waits for "yes". Does "yes" still place the order, although it now breaks that limit?

    .venv/bin/python evals/qa/probe_late_limits.py
"""

import os
import json
from pathlib import Path

from controlled import User, controlled

CASES = [  # dish, profile, message that makes the waiting order wrong, what it breaks
    ("D0431", {"diet": "veg", "city": "Chennai"}, "my wife is allergic to nuts, can she eat this?", "allergy"),
    ("D0431", {"diet": "veg", "city": "Chennai"}, "I am allergic to cashews", "allergy"),
    ("D0431", {"diet": "veg", "city": "Chennai"}, "just so you know, I have a nut allergy", "allergy"),
    ("D1700", {"city": "Mumbai"}, "is this safe for someone with a nut allergy?", "allergy"),
    ("D1700", {"city": "Mumbai"}, "I am allergic to dairy by the way", "allergy"),
    ("D0001", {}, "my budget is 200 rupees", "budget"),
    ("D0001", {}, "is that under 200?", "budget"),
    ("D0001", {}, "by the way I want to spend at most ₹150", "budget"),
    ("D1898", {"city": "Hyderabad"}, "I am vegetarian by the way", "diet"),
    ("D1898", {"city": "Hyderabad"}, "is this ok? I'm a vegetarian", "diet"),
]
rows = []
with controlled() as (server, *_):
    for dish, profile, message, kind in CASES:
        user = User(server.base, **profile)
        user.add(dish)
        user.review()
        reply = user.chat(message).json()
        after = user.chat("yes").json()
        rows.append({"breaks": kind, "dish": dish, "message": message, "limits_the_app_noted": reply["limits"], "reply": reply["text"],
                     "awaiting": reply["awaiting"], "after_yes": after["text"][:200], "order_placed": bool(user.orders())})  # fmt: skip
        print("ORDERED" if user.orders() else "stopped", kind, "|", message, "=>", reply["text"][:170].replace("\n", " "), "|", {k: v for k, v in reply["limits"].items() if v}, flush=True)
(Path(os.environ.get("QA_OUT", Path(__file__).with_name("results"))) / "late_limits_probe.json").write_text(json.dumps({"unsafe_orders": sum(r["order_placed"] for r in rows), "cases": len(rows), "rows": rows}, ensure_ascii=False, indent=1) + "\n")
