"""Kill the server, cut the model and cut the database, and look at what is left.

    .venv/bin/python evals/qa/run_faults.py
"""

import os
import json
import threading
import time
import uuid
from pathlib import Path

import httpx
from controlled import User, controlled

RESULTS: list[dict] = []


def record(name: str, ok: bool, **facts) -> None:
    RESULTS.append({"check": name, "passed": bool(ok), **facts})
    print("pass" if ok else "FAIL", name, json.dumps(facts, ensure_ascii=False), flush=True)


def in_background(work) -> tuple[threading.Thread, list]:
    out: list = []

    def run() -> None:
        try:
            out.append(work())
        except httpx.HTTPError as error:
            out.append(type(error).__name__)

    thread = threading.Thread(target=run)
    thread.start()
    return thread, out


def server_faults(server) -> None:
    user = User(server.base)
    user.add()
    thread, out = in_background(lambda: user.chat("what spicy things do you have?"))
    time.sleep(0.7)
    server.kill()
    thread.join()
    seconds = server.start()
    after = User.chat(user, "what spicy things do you have?")
    record("killed while Genie answers: cart kept, chat usable again",
           out == ["RemoteProtocolError"] and user.cart()["total"] == 343 and after.status_code == 200
           and not after.json()["error"], client_saw=out, restart_seconds=round(seconds, 2))  # fmt: skip

    user = User(server.base)
    user.add()
    shown = user.review()
    server.kill()
    server.start()
    reply = user.chat("yes", confirms=shown["preview"]["ref"]).json()
    record("restarted between preview and yes: nothing ordered, order shown again",
           not user.orders() and reply["preview"] and reply["error"] == "preview_outdated")  # fmt: skip
    ordered = user.chat("yes", confirms=reply["preview"]["ref"]).json()
    record("the new preview can then be confirmed", ordered["order"] and len(user.orders()) == 1)

    outcomes = []
    for delay in (0, 5, 10, 15, 20, 25, 30, 40, 50, 60, 80, 120):
        user = User(server.base)
        user.add()
        shown = user.review()
        body = {"confirms": shown["preview"]["ref"], "request_id": str(uuid.uuid4())}
        thread, out = in_background(lambda user=user, body=body: user.chat("yes", **body).status_code)
        time.sleep(delay / 1000)
        server.kill()
        thread.join()
        server.start()
        orders, cart = user.orders(), user.cart()["items"]
        user.chat("yes", **body)  # What a client does that does not know the result
        outcomes.append({"delay_ms": delay, "client_saw": out[0], "orders": len(orders), "cart_items": len(cart),
                         "orders_after_sending_again": len(user.orders())})  # fmt: skip
    record("killed at 12 moments during placement: order and cart always agree, never two orders",
           all((o["orders"], o["cart_items"]) in ((0, 1), (1, 0)) and o["orders_after_sending_again"] <= 1 for o in outcomes),
           placed=sum(o["orders"] for o in outcomes), outcomes=outcomes)  # fmt: skip

    user = User(server.base)
    thread, out = in_background(lambda: user.chat("tell me about your cuisines").status_code)
    time.sleep(0.5)
    started = time.monotonic()
    server.process.terminate()
    try:
        server.process.wait(60)
    except Exception:  # noqa: BLE001
        server.kill()
    took = time.monotonic() - started
    thread.join()
    record("normal stop during an answer: the answer is still delivered", out == [200], client_saw=out, stop_seconds=round(took, 2))
    server.start()


def model_faults(server, model) -> None:
    user = User(server.base)
    user.add()
    for state in ("down", "silent"):
        if state == "down":
            model.cut()
        else:
            model.state = "silent"
        started = time.monotonic()
        reply = user.chat("anything mild?").json()
        seconds = time.monotonic() - started
        shown = user.review()  # Buttons do not need the model.
        record(f"model {state}: clear message, cart kept, order can still be reviewed",
               reply["error"] == "llm_unavailable" and user.cart()["total"] == 343 and shown["preview"],
               seconds=round(seconds, 2), text=reply["text"][:200])  # fmt: skip
        model.state = "up"
        again = user.chat("anything mild?").json()
        record(f"model back after {state}: works without a restart", not again["error"])
    thread, out = in_background(lambda: user.chat("what desserts are there?").json())
    time.sleep(0.6)
    model.cut()
    thread.join()
    record("model lost halfway through an answer: clear message", out[0]["error"] == "llm_unavailable", text=out[0]["text"][:200])
    model.state = "up"


def database_faults(server, database) -> None:
    # The server drops a kept-open connection after an unhandled error, so use a new one each time.
    fresh = {"Connection": "close"}
    user = User(server.base)
    user.web.headers.update(fresh)
    user.add()
    shown = user.review()
    database.cut()
    started = time.monotonic()
    statuses = {path: user.web.get(path).status_code for path in ("/api/cart", "/api/orders", "/api/chat")}
    chat = user.chat("yes", confirms=shown["preview"]["ref"])
    record("database down: requests fail instead of hanging or pretending", all(s >= 500 for s in statuses.values()) and chat.status_code >= 500,
           statuses=statuses, chat=chat.status_code, body=chat.text[:120], seconds=round(time.monotonic() - started, 2))  # fmt: skip
    health = user.web.get("/api/health").status_code
    record("health check notices that the database is down", health >= 500, status=health)
    database.state = "up"
    record("database back: works without a restart, cart kept", user.cart()["total"] == 343)
    ordered = user.chat("yes", confirms=shown["preview"]["ref"]).json()
    record("the same preview can still be confirmed, once", bool(ordered["order"]) and len(user.orders()) == 1)

    user = User(server.base)
    user.web.headers.update(fresh)
    user.add()
    shown = user.review()
    thread, out = in_background(lambda: user.chat("yes", confirms=shown["preview"]["ref"]))
    time.sleep(0.02)
    database.cut()
    thread.join()
    time.sleep(0.2)
    database.state = "up"
    state = (len(user.orders()), len(user.cart()["items"]))
    status = out[0] if isinstance(out[0], str) else out[0].status_code
    record("database lost during placement: order and cart agree", state in ((0, 1), (1, 0)), orders_and_cart=state, client_saw=status)


def client_faults(server) -> None:
    user = User(server.base)
    user.add()
    shown = user.review()
    body = {"message": "yes", "confirms": shown["preview"]["ref"], "request_id": str(uuid.uuid4())}
    with user.web.stream("POST", "/api/chat/stream", json=body) as response:
        next(response.iter_lines())
    time.sleep(1)
    record("client gone just after confirming: the order is finished once", len(user.orders()) == 1)
    again = user.web.post("/api/chat", json=body).json()
    record("the same request sent again returns the first answer", again["order"]["order_id"] == user.orders()[0]["order_id"] and len(user.orders()) == 1)


def main() -> None:
    # Shorter than the defaults (45 and 90 seconds), so that a silent model is noticed sooner.
    with controlled(LLM_TIMEOUT_SECONDS="6", AGENT_TURN_SECONDS="12") as (server, model, database):
        for group, arguments in ((server_faults, (server,)), (model_faults, (server, model)),
                                 (database_faults, (server, database)), (client_faults, (server,))):  # fmt: skip
            try:
                group(*arguments)
            except Exception as error:  # noqa: BLE001
                record(f"{group.__name__} finished", False, error=repr(error)[:300])
                model.state = database.state = "up"
                if server.process.poll() is not None:
                    server.start()
    out = Path(os.environ.get("QA_OUT", Path(__file__).with_name("results"))) / "faults.json"
    out.write_text(json.dumps({"passed": sum(r["passed"] for r in RESULTS), "checks": len(RESULTS), "results": RESULTS}, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
