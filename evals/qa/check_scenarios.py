"""Check, with the dataset files only, that every expected outcome is possible and unambiguous.

    .venv/bin/python evals/qa/check_scenarios.py
"""

import hashlib
import json
import sys
from pathlib import Path

from ground_truth import DISHES, INTENTS, RESTAURANTS, allowed, fits, orderable

HERE = Path(__file__).parent


def main() -> None:
    raw = (HERE / "scenarios.json").read_bytes()
    problems = []
    official = {intent["text"].lower().strip() for intent in INTENTS}
    for scenario in json.loads(raw):
        profile, rules = scenario["profile"], {}
        for number, step in enumerate(scenario["steps"], 1):
            rules |= step.get("rules", {})
            where = f"{scenario['id']} step {number}"
            if step.get("say", "").lower().strip() in official:
                problems.append(f"{where}: same text as an official intent")
            expect = step.get("expect", {})
            wanted = [expect[k] for k in ("cart_all", "ordered_all", "offers") if k in expect]
            wanted += expect.get("cart_any", [])
            menu = [d for d in DISHES.values() if orderable(d, profile["city"]) and allowed(d, profile, rules)]
            for want in wanted:
                found = [d for d in menu if fits(d, want, menu)]
                if not found:
                    problems.append(f"{where}: nothing in the dataset fits {want}")
                    continue
                quantity = expect.get("quantity") or expect.get("ordered_quantity") or 1
                if "cart_any" in expect:
                    quantity = 1
                limit = rules.get("max_total")
                if limit and min(d["price"] for d in found) * quantity > limit:
                    problems.append(f"{where}: {want} x {quantity} cannot stay within {limit}")
            if "cart_any" in expect and len(expect["cart_any"]) > 1:
                shared = set.intersection(*({d["restaurant_id"] for d in menu if fits(d, w, menu)}
                                            for w in expect["cart_any"]))  # fmt: skip
                if not shared:
                    problems.append(f"{where}: no restaurant sells all of {expect['cart_any']}")
            for bad in (expect.get("cart_none"),):
                requested_exists = bad and any(fits(d, bad, []) for d in DISHES.values())
                if bad and not requested_exists and scenario["category"] != "missing_item":
                    problems.append(f"{where}: {bad} never matches, so the check would mean nothing")
    print(f"{len(json.loads(raw))} scenarios, sha256 {hashlib.sha256(raw).hexdigest()}")
    print("\n".join(problems) or "Every expected outcome is possible")
    assert all(place in RESTAURANTS for place in ("R023", "R041", "R077", "R091", "R111"))
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
