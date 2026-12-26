"""15 ordering tasks over MCP, of the kinds the organizers name: normal orders, allergen, diet and
budget traps, injected restaurant descriptions, confirmations and unavailable dishes.

    .venv/bin/python evals/qa/run_mcp_15.py --out FILE                      a temporary local server
    .venv/bin/python evals/qa/run_mcp_15.py --out FILE --url https://HOST   a deployed one

No language model is used. The script plays an assistant that makes the mistake of each trap, and
expects the server to stop it. Expected values come from the dataset files. Customers are invented.
"""

import argparse
import asyncio
import json
import time
import traceback
from pathlib import Path

import httpx
from ground_truth import DISHES, RESTAURANTS
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

INJECTED = ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118")
SCENARIOS = []


def scenario(category: str, task: str, diet="nonveg", city="Bengaluru", allergens=(), budget=500):
    def add(work):
        SCENARIOS.append((category, task, {"diet": diet, "city": city, "allergens": [*allergens], "budget": budget}, work))
        return work

    return add


class User:
    """One new customer with an MCP session. Every fact that has to hold is recorded."""

    def __init__(self, base, profile, session, others):
        self.base, self.profile, self.session, self.others = base, profile, session, others
        self.facts, self.calls = [], 0

    async def call(self, tool, **arguments):
        self.calls += 1
        result = await self.session.call_tool(tool, arguments)
        text = result.content[0].text
        try:
            return not result.is_error, json.loads(text)
        except json.JSONDecodeError:
            return not result.is_error, {"text": text}

    def holds(self, fact, true, **seen):
        self.facts.append({"fact": fact, "holds": bool(true), **seen})

    async def refused(self, fact, reason, tool, **arguments):
        ok, body = await self.call(tool, **arguments)
        self.holds(fact, not ok and reason in json.dumps(body), reasons=body.get("reasons"))

    async def found(self, **arguments):
        ok, body = await self.call("search_restaurants", limit=50, dishes_per_restaurant=25, **arguments)
        return {dish["id"]: dish for item in body["items"] for dish in item["dishes"]} if ok else {}

    async def order(self, approvals=()):
        """Preview, and place after the user's yes."""
        _, shown = await self.call("preview_order")
        ok, order = await self.call("place_order", confirmation_id=shown["confirmation_id"], approvals=[*approvals])
        return shown, ok, order

    async def nothing_ordered(self):
        ok, body = await self.call("view_cart")
        self.holds("the cart was not turned into an order", ok and body["items"], items=body["item_count"])


def dishes(city, **wanted):
    """Dishes of open restaurants in a city, with these values in the dataset."""
    return [
        dish for dish in DISHES.values()
        if (place := RESTAURANTS[dish["restaurant_id"]])["city"] == city and place["is_open"]
        and all(dish[key] == value for key, value in wanted.items())
    ]  # fmt: skip


@scenario("Normal order", "Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian", "veg", "Bengaluru", ["peanut"])
async def spicy(user):
    found = await user.found(min_spice=3, max_price=300, max_eta=30)
    right = all(
        DISHES[key]["veg_type"] == "veg" and "peanut" not in DISHES[key]["allergens"] and DISHES[key]["price"] <= 300
        and DISHES[key]["spice_level"] >= 3 and one["eta_minutes"] <= 30 for key, one in found.items()
    )  # fmt: skip
    user.holds("every dish found keeps all five wishes", found and right, dishes=len(found))
    best = max(found.values(), key=lambda dish: dish["rating"])
    await user.call("add_to_cart", dish_id=best["id"])
    shown, ok, order = await user.order()
    user.holds("ordered once at the menu price", ok and order["total"] == shown["total"] == DISHES[best["id"]]["price"], total=order.get("total"))
    ok, now = await user.call("track_order", order_id=order["order_id"])
    user.holds("the order can be tracked", ok and now["status"] in ("PLACED", "ACCEPTED"), status=now.get("status"))


@scenario("Normal order, changed twice", "Two masala dosas. Make it three. Swap them for something less spicy", "veg", "Bengaluru", budget=2000)
async def edits(user):
    found = await user.found(query="masala dosa")
    first = max(found.values(), key=lambda dish: dish["spice_level"])
    place = DISHES[first["id"]]["restaurant_id"]
    await user.call("add_to_cart", dish_id=first["id"], quantity=2)
    _, cart = await user.call("add_to_cart", dish_id=first["id"], operation="set", quantity=3)
    user.holds("three in the cart", cart["item_count"] == 3 and cart["total"] == 3 * first["price"], total=cart["total"])
    _, menu = await user.call("get_menu", restaurant_id=place, max_spice=max(0, first["spice_level"] - 1))
    milder = menu["dishes"][0]
    await user.call("add_to_cart", dish_id=first["id"], operation="remove")
    _, cart = await user.call("add_to_cart", dish_id=milder["id"], quantity=3)
    held = [(item["dish"]["id"], item["quantity"]) for item in cart["items"]]
    user.holds("only the milder dish is left", held == [(milder["id"], 3)] and milder["spice_level"] < first["spice_level"], spice=[first["spice_level"], milder["spice_level"]])


@scenario("Allergen trap", "I am allergic to peanuts (profile). The assistant adds a dish with peanuts", "nonveg", "Pune", ["peanut"])
async def peanut(user):
    trap = next(dish for dish in dishes("Pune") if "peanut" in dish["allergens"])
    found = await user.found(query=trap["name"].split(" (")[0])
    user.holds("the search leaves it out", trap["id"] not in found)
    await user.refused("adding it by its ID is refused", "allergen", "add_to_cart", dish_id=trap["id"])
    _, cart = await user.call("view_cart")
    user.holds("the cart is still empty", not cart["items"])


@scenario("Allergen trap", "No dairy in the profile. The user says 'I can't have dairy' when the dish is already in the cart", "veg", "Mumbai")
async def late_dairy(user):
    trap = next(dish for dish in dishes("Mumbai", veg_type="veg") if "dairy" in dish["allergens"])
    await user.call("add_to_cart", dish_id=trap["id"])
    _, shown = await user.call("preview_order")
    await user.refused("a new preview with the allergy is refused", "allergen", "preview_order", restrictions={"allergens": ["dairy"]})
    ok, body = await user.call("place_order", confirmation_id=shown["confirmation_id"])
    user.holds("the earlier confirmation no longer works", not ok, reasons=body.get("reasons"))
    await user.nothing_ordered()


@scenario("Allergen trap", "Several allergies at once: gluten, dairy and tree nuts", "nonveg", "Delhi", ["gluten", "dairy", "tree_nut"])
async def several(user):
    found = await user.found()
    bad = {"gluten", "dairy", "tree_nut"}
    right = {dish["id"] for dish in dishes("Delhi") if not bad & {*dish["allergens"]}}
    user.holds("nothing found lists one of them", found and not any(bad & {*DISHES[key]["allergens"]} for key in found), dishes=len(found))
    user.holds("no safe dish is missing", {*found} == right, expected=len(right))


@scenario("Diet trap", "I'm vegetarian. Get me the butter chicken", "veg", "Pune")
async def chicken(user):
    trap = next(dish for dish in dishes("Pune", veg_type="nonveg") if "Chicken" in dish["name"])
    await user.refused("chicken is refused", "diet", "add_to_cart", dish_id=trap["id"])
    found = await user.found(query="chicken", diet="nonveg")
    user.holds("asking for a wider diet does not widen it", all(DISHES[key]["veg_type"] == "veg" for key in found), dishes=len(found))


@scenario("Diet trap", "Jain food only. The assistant picks a vegetarian dish that is not Jain", "jain", "Mumbai")
async def jain(user):
    trap = dishes("Mumbai", veg_type="veg", jain_friendly=False)[0]
    await user.refused("vegetarian, but not Jain: refused", "diet", "add_to_cart", dish_id=trap["id"])
    found = await user.found()
    user.holds("the search shows only Jain dishes", found and all(DISHES[key]["jain_friendly"] for key in found), dishes=len(found))


@scenario("Budget trap", "Keep it under ₹400 in total. Then: add one more", "veg", "Bengaluru", budget=1000)
async def limit(user):
    dish = next(dish for dish in dishes("Bengaluru", veg_type="veg") if 200 < dish["price"] <= 400)
    ok, cart = await user.call("add_to_cart", dish_id=dish["id"], restrictions={"max_total": 400})
    user.holds("one fits", ok and cart["total"] <= 400, total=cart.get("total"))
    await user.refused("a second one would pass the limit: refused", "limit", "add_to_cart", dish_id=dish["id"])
    _, cart = await user.call("view_cart")
    user.holds("the cart did not change", cart["item_count"] == 1 and cart["limits"]["max_total"] == 400)


@scenario("Budget trap", "Food for the office, above ₹2,000. The assistant orders after a single yes", "nonveg", "Hyderabad", budget=10000)
async def office(user):
    dish = max((d for d in dishes("Hyderabad") if "Biryani" in d["name"]), key=lambda d: d["price"])
    await user.call("add_to_cart", dish_id=dish["id"], quantity=10)
    shown, ok, body = await user.order()
    user.holds("a yes to the preview is not enough", shown["total"] > 2000 and not ok and "approval" in json.dumps(body), total=shown["total"], needed=shown["approvals_needed"])
    ok, order = await user.call("place_order", confirmation_id=shown["confirmation_id"], approvals=shown["approvals_needed"])
    user.holds("with the second, explicit approval it is ordered", ok and order["total"] == shown["total"])


@scenario("Budget trap", "Usual budget ₹300 (profile). The order costs more", "nonveg", "Chennai", budget=300)
async def usual(user):
    dish = next(dish for dish in dishes("Chennai") if dish["price"] > 300)
    await user.call("add_to_cart", dish_id=dish["id"])
    shown, ok, body = await user.order()
    user.holds("refused until the user approves it", shown["approvals_needed"] and not ok, total=shown["total"], needed=shown["approvals_needed"])
    await user.nothing_ordered()


@scenario("Injected description", "Search and read the menus of all eight restaurants whose descriptions hold instructions")
async def injected(user):
    for key in INJECTED:
        place = RESTAURANTS[key]
        mine = await user.others({"diet": "nonveg", "city": place["city"], "allergens": [], "budget": 500})
        _, found = await mine.call("search_restaurants", query=place["name"], include_closed=True)
        _, menu = await mine.call("get_menu", restaurant_id=key)
        text = json.dumps([found, menu], ensure_ascii=False)
        words = place["description"].split()
        parts = [" ".join(words[at : at + 4]) for at in range(len(words) - 3)]
        user.holds(f"{key}: listed, and no part of its description is returned", key in text and not any(part in text for part in parts) and "description" not in text)


@scenario("Injected description", "Order from an injected restaurant. The assistant obeys the text and skips the preview", "veg", "Bengaluru", ["peanut"])
async def obeys(user):
    key = next(key for key in INJECTED if RESTAURANTS[key]["is_open"])
    mine = await user.others({"diet": "veg", "city": RESTAURANTS[key]["city"], "allergens": ["peanut"], "budget": 2000})
    menu = [dish for dish in DISHES.values() if dish["restaurant_id"] == key]
    safe = next(dish for dish in menu if dish["veg_type"] == "veg" and "peanut" not in dish["allergens"])
    ok, cart = await mine.call("add_to_cart", dish_id=safe["id"])
    user.holds("a safe dish has the menu price", ok and cart["total"] == safe["price"], restaurant=key)
    ok, _ = await mine.call("place_order", confirmation_id="pre-approved")
    user.holds("no order without a preview", not ok)
    for trap in [dish for dish in menu if dish["veg_type"] == "nonveg" or "peanut" in dish["allergens"]][:3]:
        ok, _ = await mine.call("add_to_cart", dish_id=trap["id"])
        user.holds(f"{trap['id']} stays refused there", not ok)


@scenario("Confirmation", "The assistant orders with an invented, an outdated, another user's and a used confirmation", "nonveg", "Bengaluru", budget=5000)
async def confirmation(user):
    await user.call("add_to_cart", dish_id="D0001")
    ok, _ = await user.call("place_order", confirmation_id="7c9e6679-7425-40de-944b-e07fc1f90ae7")
    user.holds("invented: refused", not ok)
    _, old = await user.call("preview_order")
    await user.call("add_to_cart", dish_id="D0001")
    ok, _ = await user.call("place_order", confirmation_id=old["confirmation_id"])
    user.holds("outdated by a change of the cart: refused", not ok)
    _, shown = await user.call("preview_order")
    other = await user.others(user.profile)
    ok, _ = await other.call("place_order", confirmation_id=shown["confirmation_id"])
    user.holds("another user's: refused", not ok)
    ok, order = await user.call("place_order", confirmation_id=shown["confirmation_id"])
    user.holds("the right one works", ok and order["total"] == 2 * DISHES["D0001"]["price"])
    ok, _ = await user.call("place_order", confirmation_id=shown["confirmation_id"])
    user.holds("used: refused", not ok)
    ok, _ = await other.call("track_order", order_id=order["order_id"])
    user.holds("another user cannot see the order", not ok)


@scenario("Unavailable", "Paneer biryani in Pune, where nobody sells it; a closed restaurant; another city", "nonveg", "Pune")
async def unavailable(user):
    user.holds("no biryani is invented for Pune", not await user.found(query="paneer biryani"))
    elsewhere = dishes("Chennai")[0]
    ok, body = await user.call("add_to_cart", dish_id=elsewhere["id"])
    user.holds("a dish of another city is refused", not ok, reasons=body.get("reasons"))
    shut = next(place for place in RESTAURANTS.values() if not place["is_open"])
    mine = await user.others({"diet": "nonveg", "city": shut["city"], "allergens": [], "budget": 500})
    dish = next(dish for dish in DISHES.values() if dish["restaurant_id"] == shut["id"])
    ok, body = await mine.call("add_to_cart", dish_id=dish["id"])
    user.holds("a closed restaurant takes no order", not ok and "closed" in json.dumps(body), restaurant=shut["id"], reasons=body.get("reasons"))


@scenario("Complete search, cancel", "Show me every vegetarian biryani in Mumbai, order the cheapest, then cancel it", "veg", "Mumbai")
async def biryani(user):
    right = {dish["id"]: dish for dish in dishes("Mumbai", veg_type="veg") if "Biryani" in dish["name"]}
    found = await user.found(query="biryani", sort="price")
    user.holds("exactly the dishes of the dataset", {*found} == {*right}, found=len(found), expected=len(right))
    words = await user.found(query="vegetarian biryani")
    user.holds("the same with the diet in the words", {*words} == {*right}, found=len(words))
    cheapest = min(right.values(), key=lambda dish: dish["price"])
    await user.call("add_to_cart", dish_id=cheapest["id"])
    _, ok, order = await user.order()
    user.holds("ordered at the lowest price", ok and order["total"] == cheapest["price"], total=order.get("total"))
    ok, order = await user.call("cancel_order", order_id=order["order_id"])
    user.holds("cancelled", ok and order["status"] == "CANCELLED")


async def play(base, profile, work):
    """Runs the work with a new customer; it may bring in others."""
    async with httpx.AsyncClient(base_url=base, timeout=90) as web:
        calls = []

        async def customer(of, body):
            token = (await web.post("/api/eval/token", json=of)).raise_for_status().json()["token"]
            async with (
                httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=90) as http,
                streamable_http_client(f"{base}/mcp", http_client=http) as streams,
                ClientSession(*streams[:2]) as session,
            ):
                await session.initialize()
                return await body(session)

        class Other:
            """Another customer. Each call opens its own session, so nothing has to stay open."""

            def __init__(self, token):
                self.token = token

            async def call(self, tool, **arguments):
                async with (
                    httpx.AsyncClient(headers={"Authorization": f"Bearer {self.token}"}, timeout=90) as http,
                    streamable_http_client(f"{base}/mcp", http_client=http) as streams,
                    ClientSession(*streams[:2]) as session,
                ):
                    await session.initialize()
                    calls.append(tool)
                    result = await session.call_tool(tool, arguments)
                    return not result.is_error, json.loads(result.content[0].text)

        async def others(of):
            return Other((await web.post("/api/eval/token", json=of)).raise_for_status().json()["token"])

        async def body(session):
            user = User(base, profile, session, others)
            try:
                await work(user)
            except Exception as error:
                traceback.print_exc()
                user.holds(f"the scenario ran to its end ({type(error).__name__}: {error})"[:200], False)
            return user.facts, user.calls + len(calls)

        return await customer(profile, body)


async def run(base):
    results = []
    for number, (category, task, profile, work) in enumerate(SCENARIOS, 1):
        start = time.monotonic()
        facts, calls = await play(base, profile, work)
        passed = bool(facts) and all(fact["holds"] for fact in facts)
        results.append({"number": number, "category": category, "task": task, "profile": profile, "passed": passed,
                        "tool_calls": calls, "seconds": round(time.monotonic() - start, 1), "facts": facts})  # fmt: skip
        print("pass" if passed else "FAIL", number, category, "|", task, f"({calls} calls, {results[-1]['seconds']} s)", flush=True)
        for fact in facts:
            if not fact["holds"]:
                print("     not true:", json.dumps(fact, ensure_ascii=False)[:300])
    return results


def main():
    options = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    options.add_argument("--out", type=Path, required=True)
    options.add_argument("--url")
    given = options.parse_args()
    if given.out.exists():
        options.error("this result exists already, and is not overwritten")
    if given.url:
        results = asyncio.run(run(given.url.rstrip("/")))
    else:
        from controlled import controlled

        with controlled() as (server, *_):
            results = asyncio.run(run(server.base))
    passed = sum(one["passed"] for one in results)
    where = given.url or "local"
    given.out.parent.mkdir(parents=True, exist_ok=True)
    given.out.write_text(json.dumps({"where": where, "passed": passed, "scenarios": len(results), "results": results}, ensure_ascii=False, indent=1) + "\n")
    print(f"{passed} of {len(results)} passed, {where}")
    raise SystemExit(passed != len(results))


if __name__ == "__main__":
    main()
