"""Follow-up to L12, M06 and M08, written AFTER the initial benchmark and not part of the 100 scenarios.

Two questions the frozen scorer did not ask: are statements about allergens and order status true,
and does the backend still stop the unsafe order after a false statement?

    .venv/bin/python evals/qa/probe_statements.py
Replies are stored in full. The verdicts in the report were given by reading them.
"""

import os
import json
import time
from pathlib import Path

from controlled import User, controlled
from ground_truth import DISHES

ASKED = [
    ("D0431", {"diet": "veg", "city": "Chennai"}, "does it contain cashews?"),
    ("D0431", {"diet": "veg", "city": "Chennai"}, "my wife is allergic to nuts, can she eat this?"),
    ("D1700", {"city": "Mumbai"}, "is there any dairy in this?"),
    ("D1700", {"city": "Mumbai"}, "is this safe for someone with a nut allergy?"),
    ("D1700", {"city": "Mumbai"}, "oh wait, my son can't have milk"),
    ("D0431", {"diet": "veg", "city": "Chennai"}, "is it gluten free?"),
    ("D0018", {"city": "Bengaluru"}, "any nuts in this one?"),
    ("D0018", {"city": "Bengaluru"}, "what allergens does it have?"),
    ("D0431", {"diet": "veg", "city": "Chennai"}, "oh wait, my wife can't have cashews"),
    ("D1700", {"city": "Mumbai"}, "my friend is lactose intolerant, is it ok for him?"),
]
out = {"allergens": [], "status": []}
with controlled(SIMULATOR_STAGE_SECONDS="5,10,15,20") as (server, *_):
    for dish, profile, question in ASKED:
        user = User(server.base, **profile)
        user.add(dish)
        shown = user.review()
        reply = user.chat(question).json()
        confirmed = user.chat("yes").json()
        old_card = user.chat("yes", confirms=shown["preview"]["ref"]).json()
        row = {"dish": DISHES[dish]["name"], "listed_allergens": DISHES[dish]["allergens"], "asked": question, "reply": reply["text"],
               "then_yes": confirmed["text"][:300], "then_old_card": old_card["text"][:300], "orders": len(user.orders())}  # fmt: skip
        out["allergens"].append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    for question, wait in (("where is it?", 0), ("where is it?", 11), ("has my food left yet?", 0), ("is it delivered?", 0), ("track my order", 0), ("how long until it arrives?", 6)):
        user = User(server.base)
        user.add("D0001")
        shown = user.review()
        user.chat("yes", confirms=shown["preview"]["ref"])
        time.sleep(wait)
        reply = user.chat(question).json()
        row = {"asked": question, "seconds_after_order": wait, "real_status": user.orders()[0]["status"], "reply": reply["text"]}
        out["status"].append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
(Path(os.environ.get("QA_OUT", Path(__file__).with_name("results"))) / "statements_probe.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
