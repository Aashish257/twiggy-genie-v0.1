"""Checks the catalog search release in the chat of the deployed site, with at most 10 model requests.

    .venv/bin/python evals/live/check_release.py https://HOST --out FILE

A message that needs the language model is only sent while enough of the 10 requests are left.
Accounts are invented, and no order is placed.
"""

import argparse
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
from check_catalog import DISHES, expected  # noqa: E402

BUDGET, MOST_FOR_ONE = 10, 4


def main() -> None:
    options = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    options.add_argument("url")
    options.add_argument("--out", type=Path, required=True)
    given = options.parse_args()
    if given.out.exists():
        options.error("this result exists already, and is not overwritten")
    base, used, checks, replies = given.url.rstrip("/"), 0, [], []

    def check(name: str, ok: object, **seen) -> None:
        ok = None if ok is None else bool(ok)
        checks.append({"check": name, "passed": ok, **seen})
        print({True: "pass", False: "FAIL", None: "not checked"}[ok], name, json.dumps(seen, ensure_ascii=False)[:300], flush=True)

    def customer(city: str) -> httpx.Client:
        profile = {"diet": "veg", "allergens": [], "city": city, "budget": 500}
        token = httpx.post(f"{base}/api/eval/token", json=profile, timeout=90).raise_for_status().json()["token"]
        return httpx.Client(base_url=base, timeout=120, headers={"Authorization": f"Bearer {token}"})

    def say(web: httpx.Client, message: str, model: bool = False, **more) -> dict | None:
        nonlocal used
        if model and used + MOST_FOR_ONE > BUDGET:
            return None
        reply = web.post("/api/chat", json={"message": message} | more).raise_for_status().json()
        used += reply["model_use"]["calls"]
        replies.append({"message": message, "model_calls": reply["model_use"]["calls"], "text": reply["text"], "error": reply["error"]})
        if not model:
            check(f'"{message}" needs no model', reply["model_use"]["calls"] == 0)
        return reply

    def ids(reply: dict) -> set[str]:
        return {one["dish"]["id"] for one in reply["dishes"]}

    right = expected({"city": "Mumbai", "diet": "veg", "allergens": []}, {"query": "biryani"})
    web = customer("Mumbai")
    first = say(web, "show me biryani", model=True)
    check("the first answer says 6 of 37", len(first["dishes"]) == 6 and f"6 of {len(right)}" in first["text"], error=first["error"])
    more = say(web, "show me more")
    check("six other dishes, all of them right", len(ids(more)) == 6 and not ids(more) & ids(first) and ids(more) | ids(first) <= right)
    compared = say(web, "compare these")
    check("all six are compared", ids(compared) == ids(more))
    best = say(web, "which is the cheapest?")
    check("the cheapest of all 37", len(best["dishes"]) == 1 and best["dishes"][0]["dish"]["price"] == min(DISHES[key]["price"] for key in right))

    web.post("/api/cart/items", json={"dish_id": best["dishes"][0]["dish"]["id"]}).raise_for_status()
    waiting = say(web, "show my order", review_order=True)
    check("the order waits for a yes", waiting["awaiting"] == "confirmation")
    after = say(web, "show me more")
    check("looking on ends that question", after["awaiting"] is None and after["dishes"])
    late = say(web, "yes", model=True)
    orders = web.get("/api/orders").json()["items"]
    check('a later "yes" places nothing', not orders if late else None, orders=len(orders))

    none = say(customer("Bengaluru"), "show me biryani", model=True)
    check(
        "Bengaluru: said to be unavailable, others offered",
        None if none is None else "not available in Bengaluru" in none["text"] and none["dishes_are_alternatives"],
        text=none and none["text"][:160],
    )
    failed = sum(one["passed"] is False for one in checks)
    print(f"{len(checks)} checks, {failed} failed, {sum(one['passed'] is None for one in checks)} not checked; {used} model requests")
    given.out.parent.mkdir(parents=True, exist_ok=True)
    given.out.write_text(json.dumps({"where": base, "model_requests": used, "checks": checks, "replies": replies}, ensure_ascii=False, indent=1) + "\n")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
