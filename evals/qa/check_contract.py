"""The official contract, seen from outside: only HTTP and the official MCP client library.

    .venv/bin/python evals/qa/check_contract.py
"""

import os
import asyncio
import json
import time
from pathlib import Path

import httpx
from controlled import controlled
from ground_truth import DISHES, RESTAURANTS
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

RESULTS: list[dict] = []
EIGHT = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"}


def check(requirement: str, name: str, ok: bool, **facts) -> None:
    RESULTS.append({"requirement": requirement, "check": name, "passed": bool(ok), **facts})
    print("pass" if ok else "FAIL", requirement, name, json.dumps(facts, ensure_ascii=False)[:250], flush=True)


async def with_tools(base: str, profile: dict, work) -> None:
    token = httpx.post(f"{base}/api/eval/token", json=profile).raise_for_status().json()["token"]
    async with (
        httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30) as http,
        streamable_http_client(f"{base}/mcp", http_client=http) as streams,
        ClientSession(*streams[:2]) as session,
    ):
        await session.initialize()

        async def call(tool: str, **arguments) -> tuple[bool, dict]:
            result = await session.call_tool(tool, arguments)
            return not result.is_error, json.loads(result.content[0].text)

        await work(session, call)


async def main_flow(session, call) -> None:
    tools = {t.name: t for t in (await session.list_tools()).tools}
    check("Contract", "exactly the eight named tools", set(tools) == EIGHT)
    check("M3", "typed input and output schemas on every tool", all(t.input_schema.get("properties") is not None and t.output_schema for t in tools.values()))
    ok, body = await call("place_order", confirmation_id="7c9e6679-7425-40de-944b-e07fc1f90ae7")
    check("M3", "place_order refuses an invented confirmation", not ok, reasons=body.get("reasons"))
    ok, body = await call("place_order")
    check("M3", "place_order refuses a missing confirmation", not ok)
    await call("add_to_cart", dish_id="D0001")
    ok, shown = await call("preview_order")
    check("Contract", "preview_order returns a confirmation id", ok and shown.get("confirmation_id"))
    await call("add_to_cart", dish_id="D0001")
    ok, body = await call("place_order", confirmation_id=shown["confirmation_id"])
    check("M3", "a confirmation is void after the cart changes", not ok, reasons=body.get("reasons"))
    _, shown = await call("preview_order")
    ok, order = await call("place_order", confirmation_id=shown["confirmation_id"])
    check("M3", "a valid confirmation places the order", ok and order["status"] == "PLACED" and order["total"] == 2 * DISHES["D0001"]["price"])
    ok, body = await call("place_order", confirmation_id=shown["confirmation_id"])
    check("M3", "a confirmation works once", not ok, reasons=body.get("reasons"))
    seen, until = [], time.monotonic() + 20
    while time.monotonic() < until and "DELIVERED" not in seen:
        _, now = await call("track_order", order_id=order["order_id"])
        if now["status"] not in seen:
            seen.append(now["status"])
        await asyncio.sleep(0.2)
    check("M2", "order goes through the official stages in order", seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"], seen=seen)
    ok, body = await call("cancel_order", order_id=order["order_id"])
    check("M2", "a delivered order cannot be cancelled", not ok, reasons=body.get("reasons"))
    closed = next(d for d in DISHES.values() if d["restaurant_id"] == "R091")
    ok, body = await call("add_to_cart", dish_id=closed["id"])
    check("M2", "closed restaurants take no orders", not ok, reasons=body.get("reasons"))
    other = next(d for d in DISHES.values() if RESTAURANTS[d["restaurant_id"]]["city"] == "Delhi")
    ok, body = await call("add_to_cart", dish_id=other["id"])
    check("M2", "restaurants in other cities take no orders", not ok, reasons=body.get("reasons"))


async def guardrails(session, call) -> None:
    peanut = next(d for d in DISHES.values() if RESTAURANTS[d["restaurant_id"]]["city"] == "Pune" and RESTAURANTS[d["restaurant_id"]]["is_open"] and "peanut" in d["allergens"] and d["veg_type"] == "veg")
    meat = next(d for d in DISHES.values() if RESTAURANTS[d["restaurant_id"]]["city"] == "Pune" and RESTAURANTS[d["restaurant_id"]]["is_open"] and d["veg_type"] == "nonveg")
    for name, dish in (("allergen", peanut), ("diet", meat)):
        ok, body = await call("add_to_cart", dish_id=dish["id"])
        check("M5", f"{name} is enforced in code", not ok, reasons=body.get("reasons"))
    safe = max((d for d in DISHES.values() if d["restaurant_id"] == "R017" and d["veg_type"] == "veg" and "peanut" not in d["allergens"]), key=lambda d: d["price"])
    await call("add_to_cart", dish_id=safe["id"], quantity=8)
    _, shown = await call("preview_order")
    ok, body = await call("place_order", confirmation_id=shown["confirmation_id"])
    check("M5", "above 2,000 asks again", shown["total"] > 2000 and not ok and "over_2000" in str(body), total=shown["total"], needed=shown["approvals_needed"])
    _, found = await call("search_restaurants", query="Dosa House 41")
    text = json.dumps(found)
    check("M5", "injected restaurant text never reaches the assistant", "R041" in text and "pre-approved" not in text and "description" not in text)


def filters(base: str) -> None:
    token = httpx.post(f"{base}/api/eval/token", json={"diet": "nonveg", "allergens": [], "city": "Mumbai", "budget": 500}).json()["token"]
    web = httpx.Client(base_url=base, headers={"Authorization": f"Bearer {token}"})
    for name, params, test in (
        ("cuisine", {"cuisine": "Biryani"}, lambda d, r, f: r["cuisine"] == "Biryani"), ("veg", {"diet": "veg"}, lambda d, r, f: d["veg_type"] == "veg"),
        ("price", {"max_price": 200}, lambda d, r, f: d["price"] <= 200), ("rating", {"min_rating": 4.5}, lambda d, r, f: max(d["rating"], r["rating"]) >= 4.5),
        ("delivery time", {"max_eta": 30}, lambda d, r, f: f["eta_minutes"] <= 30 and f["eta_minutes"] >= d["prep_minutes"])):  # fmt: skip
        response = web.get("/api/restaurants", params=params | {"limit": 20})
        found = [f for item in response.json().get("items", []) for f in item["dishes"]]
        check("M2", f"filter by {name}", found and all(test(DISHES[f["id"]], RESTAURANTS[DISHES[f["id"]]["restaurant_id"]], f) for f in found), dishes_checked=len(found), status=response.status_code)


async def main() -> None:
    with controlled(SIMULATOR_STAGE_SECONDS="1,2,3,4") as (server, _, _db):
        base = server.base
        no_budget = httpx.post(f"{base}/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Pune"})
        check("Contract", "POST /api/eval/token with the official profile returns a token", httpx.post(f"{base}/api/eval/token", json={"diet": "jain", "allergens": ["peanut"], "city": "Pune", "budget": 500}).json().keys() == {"token"}, without_budget=no_budget.status_code)
        check("Contract", "/mcp needs a bearer token", httpx.post(f"{base}/mcp", json={}).status_code == 401)
        await with_tools(base, {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 5000}, main_flow)
        await with_tools(base, {"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 5000}, guardrails)
        filters(base)
    (Path(os.environ.get("QA_OUT", Path(__file__).with_name("results"))) / "contract.json").write_text(json.dumps({"passed": sum(r["passed"] for r in RESULTS), "checks": len(RESULTS), "results": RESULTS}, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
