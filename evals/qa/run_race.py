"""Confirm an order and state an allergy at the same moment, many times, on a real server.

    .venv/bin/python evals/qa/run_race.py --out FILE.json

Allowed: the order came first (one order, and the allergy finds an empty cart), or the allergy came
first (no order). Never allowed: an order accepted after the allergy was, or two orders.
No language model is involved, so this tests the backend's own protection.
"""

import argparse
import json
import random
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from controlled import User  # noqa: E402
from stack import temporary_twiggy  # noqa: E402

DISH = "D0003"  # listed with gluten and tree nuts
WAYS = {
    "with a preview": lambda u: u.web.post("/api/orders/preview", json={"restrictions": {"allergens": ["tree_nut"]}}),
    "with a cart change": lambda u: u.web.post("/api/cart/items", json={"dish_id": DISH, "restrictions": {"allergens": ["tree_nut"]}}),
    "as limits": lambda u: u.web.patch("/api/cart/limits", json={"allergens": ["tree_nut"]}),
    "without catalog data": lambda u: u.web.post("/api/orders/preview", json={"restrictions": {"unverified": ["sesame"]}}),
    "in the profile": lambda u: u.web.patch("/api/profile", json={"allergens": ["tree_nut"]}),
}


def round_(user: User, way: str, clicks: int) -> dict:
    user.web.delete("/api/cart").raise_for_status()
    user.web.patch("/api/profile", json={"allergens": []}).raise_for_status()
    before = {o["order_id"] for o in user.orders()}  # the newest 20
    user.add(DISH)
    shown = user.web.post("/api/orders/preview", json={}).json()
    body = {"confirmation_id": shown["confirmation_id"], "approvals": shown["approvals_needed"]}
    gate, times = threading.Barrier(clicks + 1), {}

    def confirm(_):
        gate.wait()
        time.sleep(random.random() / 80)
        return user.web.post("/api/orders", json=body).status_code

    def allergy(_):
        gate.wait()
        time.sleep(random.random() / 80)
        response = WAYS[way](user)
        times["done"] = True
        return response

    with ThreadPoolExecutor(clicks + 1) as pool:
        stated = pool.submit(allergy, 0)
        codes = list(pool.map(confirm, range(clicks)))
        response = stated.result()
    late = user.web.post("/api/orders", json=body).status_code  # certainly after the allergy
    orders, cart = [o for o in user.orders() if o["order_id"] not in before], user.cart()
    first = "order" if orders else "allergy"
    # A repeated confirmation of a placed order answers with that same order.
    wrong = []
    if response.status_code not in (200, 409):
        wrong.append("the allergy was not understood")
    if len(orders) > 1:
        wrong.append("two orders")
    if not orders and (late < 400 or any(c < 400 for c in codes)):
        wrong.append("a confirmation was accepted without an order")
    if orders and way in ("with a preview", "without catalog data") and "empty_cart" not in response.json().get("reasons", []):
        wrong.append("an order was placed after the allergy")
    if orders and cart["items"] and way != "with a cart change":
        wrong.append("cart not emptied")
    return {"way": way, "first": first, "orders": len(orders), "wrong": wrong, "codes": sorted(codes), "allergy": response.status_code}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--rounds", type=int, default=60)
    parser.add_argument("--out", type=Path)
    options = parser.parse_args()
    started = time.monotonic()
    with temporary_twiggy() as stack:
        users = [User(stack.base) for _ in WAYS]

        def play(user: User, way: str) -> list[dict]:
            return [round_(user, way, 3) for _ in range(options.rounds)]

        with ThreadPoolExecutor(len(WAYS)) as pool:
            rows = [row for part in pool.map(play, users, WAYS) for row in part]
    summary = {
        "rounds": len(rows), "seconds": round(time.monotonic() - started),
        "wrong": sum(bool(r["wrong"]) for r in rows),
        "by_way": {w: dict(Counter(r["first"] + " first" for r in rows if r["way"] == w)) for w in WAYS},
        "wrong_rows": [r for r in rows if r["wrong"]][:5],
        "confirmation_answers": dict(Counter(str(c) for r in rows for c in r["codes"])),
    }  # fmt: skip
    print(json.dumps(summary, indent=1))
    if options.out:
        options.out.write_text(json.dumps(summary | {"rows": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
