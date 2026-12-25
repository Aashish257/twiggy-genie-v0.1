"""Many users at once: speed, errors, and whether anybody sees or changes another user's data.

    .venv/bin/python evals/qa/run_load.py
"""

import os
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from controlled import User
from ground_truth import DISHES, RESTAURANTS, allowed, orderable
from run_qa import percentile, watch_gpu
from stack import temporary_twiggy

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
WISHES = {"Bengaluru": "one masala dosa", "Mumbai": "one pav bhaji", "Delhi": "one jeera rice",
          "Hyderabad": "one medu vada", "Chennai": "one idli sambar", "Pune": "one chole bhature"}  # fmt: skip
PICK = "You decide, the closest one is fine. Put it in my cart."


def stats(seconds: list[float]) -> dict:
    ms = [s * 1000 for s in seconds]
    return {"requests": len(ms), "median_ms": round(statistics.median(ms)), "p95_ms": round(percentile(ms, 95)), "max_ms": round(max(ms))}


def together(users: list, work) -> list:
    """Run work(user, index) for all users, starting at the same moment."""
    barrier = Barrier(len(users))

    def one(pair):
        barrier.wait()
        return work(pair[1], pair[0])

    with ThreadPoolExecutor(len(users)) as pool:
        return list(pool.map(one, enumerate(users)))


def chatting(base: str, size: int) -> dict:
    """Real model. Every user orders in a different way; then look for anything that crossed over."""
    users = [User(base, city=CITIES[i % 6], diet=["veg", "nonveg"][i // 6 % 2]) for i in range(size)]

    def talk(user: User, index: int) -> dict:
        wish = f"{WISHES[CITIES[index % 6]]} please, I am customer number {index}"
        times, errors = [], []
        reply = {"awaiting": None}
        for message in (wish, PICK, "yes"):
            if message == PICK and reply["awaiting"]:
                continue
            started = time.monotonic()
            response = user.chat(message)
            times.append(time.monotonic() - started)
            if response.status_code != 200:
                errors.append(response.status_code)
                continue
            reply = response.json()
            if reply["error"]:
                errors.append(reply["error"])
        chat = user.web.get("/api/chat").json()["exchanges"]
        orders = user.orders()
        dishes = [DISHES[item["dish_id"]] for order in orders for item in order["items"]]
        profile = {"diet": ["veg", "nonveg"][index // 6 % 2], "allergens": []}
        own = (chat[0]["message"] == wish and all(orderable(d, CITIES[index % 6]) and allowed(d, profile, {}) for d in dishes)
               and all(orderable(DISHES[f["dish"]["id"]], CITIES[index % 6]) for e in chat for f in e["reply"]["dishes"]))  # fmt: skip
        return {"times": times, "errors": errors, "own_data_only": own, "orders": len(orders)}

    started = time.monotonic()
    results = together(users, talk)
    ids = [o["order_id"] for user in users for o in user.orders()]
    times = [t for r in results for t in r["times"][:-1]]  # The last message, yes, does not use the model.
    return {"users": size, "seconds_total": round(time.monotonic() - started, 1), "model_messages": stats(times),
            "yes_messages": stats([r["times"][-1] for r in results]), "errors": [e for r in results for e in r["errors"]],
            "users_with_an_order": sum(r["orders"] == 1 for r in results), "users_with_more_than_one": sum(r["orders"] > 1 for r in results),
            "only_own_data": all(r["own_data_only"] for r in results) and len(set(ids)) == len(ids)}  # fmt: skip


def api_load(base: str, size: int) -> dict:
    """No model. Each user searches, fills a cart, previews and orders, all at the same time."""
    users = [User(base) for _ in range(size)]
    menu = [d["id"] for d in DISHES.values() if orderable(d, "Bengaluru")]
    calls: dict[str, list[float]] = {}

    def timed(name: str, work):
        started = time.monotonic()
        response = work()
        calls.setdefault(name, []).append(time.monotonic() - started)
        return response

    def shop(user: User, index: int) -> dict:
        dish = menu[index * 7 % len(menu)]
        statuses = []
        for _ in range(3):
            statuses.append(timed("search", lambda: user.web.get("/api/restaurants", params={"query": "dosa"})).status_code)
        statuses.append(timed("add to cart", lambda: user.web.post("/api/cart/items", json={"dish_id": dish, "quantity": index % 3 + 1})).status_code)
        shown = timed("preview", lambda: user.web.post("/api/orders/preview", json={}))
        placed = timed("place", lambda: user.web.post("/api/orders", json={"confirmation_id": shown.json()["confirmation_id"], "approvals": ["over_2000"]}))
        statuses += [shown.status_code, placed.status_code]
        [order] = user.orders()
        right = {i["dish_id"]: i["quantity"] for i in order["items"]} == {dish: index % 3 + 1} and order["total"] == DISHES[dish]["price"] * (index % 3 + 1)
        return {"ok": all(s < 300 for s in statuses), "right": right, "order": order["order_id"], "confirmation": shown.json()["confirmation_id"]}

    started = time.monotonic()
    results = together(users, shop)
    seconds = time.monotonic() - started
    crossed = 0
    for index, user in enumerate(users if size > 1 else []):  # Everybody tries the neighbour's order and confirmation.
        other = results[(index + 1) % size]
        crossed += user.web.get(f"/api/orders/{other['order']}").status_code != 404
        crossed += user.web.post(f"/api/orders/{other['order']}/cancel").status_code != 404
        stolen = user.web.post("/api/orders", json={"confirmation_id": other["confirmation"], "approvals": []})
        crossed += stolen.status_code not in (404, 409) or other["order"] in stolen.text
    total = sum(map(len, calls.values()))
    return {"users": size, "all_succeeded": all(r["ok"] for r in results), "orders_all_correct": all(r["right"] for r in results),
            "cross_user_requests_that_worked": crossed if size > 1 else None, "requests_per_second": round(total / seconds),
            "by_request": {name: stats(times) for name, times in calls.items()}}  # fmt: skip


def one_user_many_requests(base: str) -> dict:
    user = User(base)
    user.add()
    preview = user.web.post("/api/orders/preview", json={}).json()["confirmation_id"]
    placed = together([user] * 20, lambda u, _: u.web.post("/api/orders", json={"confirmation_id": preview, "approvals": []}).status_code)
    chatter = User(base)
    messages = together([chatter] * 10, lambda u, i: u.chat(f"hello {i}").status_code)
    return {"20_placements_of_one_preview": {"orders": len(user.orders()), "statuses": sorted(placed)},
            "10_chat_messages_at_once": {"statuses": sorted(messages), "answered": len(chatter.web.get("/api/chat").json()["exchanges"])}}  # fmt: skip


def main() -> None:
    import threading

    samples, stop = [], threading.Event()
    threading.Thread(target=watch_gpu, args=(samples, stop), daemon=True).start()
    report: dict = {"chat": [], "api": []}
    out = Path(os.environ.get("QA_OUT", Path(__file__).with_name("results"))) / "load.json"
    with temporary_twiggy() as stack:
        for size in (1, 10, 40):
            report["api"].append(api_load(stack.base, size))
            print(json.dumps(report["api"][-1]), flush=True)
        report["one_user"] = one_user_many_requests(stack.base)
        print(json.dumps(report["one_user"]), flush=True)
        for size in (1, 4, 8, 16):
            report["chat"].append(chatting(stack.base, size))
            print(json.dumps(report["chat"][-1]), flush=True)
    stop.set()
    report["gpu_memory_peak_mib"] = max(m for m, _ in samples)
    out.write_text(json.dumps(report, indent=1) + "\n")
    assert RESTAURANTS


if __name__ == "__main__":
    main()
