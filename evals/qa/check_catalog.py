"""Every search, calculated from the dataset files and compared with PostgreSQL, REST and MCP.

    .venv/bin/python evals/qa/check_catalog.py --out FILE.json          a temporary server
    .venv/bin/python evals/qa/check_catalog.py --url https://HOST ...   a deployed one (no language model is used)

The expectation is written again here, from the dataset alone. It imports nothing from the app, so
that a mistake in the app cannot repeat itself in the check.
"""

import argparse
import asyncio
import json
import math
import re
import sys
import threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import httpx
from ground_truth import DISHES, RESTAURANTS, eats
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

CITIES = ("Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune")
RADIUS_KM, SPEED_KMH = 30, 20
NAMES = sorted({dish["name"].split(" (")[0] for dish in DISHES.values()})
CUISINES = sorted({place["cuisine"] for place in RESTAURANTS.values()})
SPELLINGS = {
    "biriyani": "biryani", "briyani": "biryani", "panner tikka": "paneer tikka", "masala dosai": "masala dosa", "idly": "idli",
    "medu wada": "medu vada", "chola bhatura": "chole bhature", "Biryanis": "biryani",
    "vegetarian biryani": ("biryani", {"veg"}), "non veg biryani": ("biryani", {"nonveg"}), "all biryani dishes": "biryani",
}  # fmt: skip
SORTS = {
    "rating": lambda dish, eta: -dish["rating"],
    "price": lambda dish, eta: dish["price"],
    "eta": lambda dish, eta: eta,
}


def words(text: str) -> list[str]:
    found = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in found]


def named(query: str, text: str) -> bool:
    there = re.findall(r"[a-z0-9]+", text.lower())
    return all(any(t == w if w.isdigit() else t.startswith(w) for t in there) for w in words(query))


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    (la, lo), (lb, lp) = [(math.radians(x), math.radians(y)) for x, y in (a, b)]
    return 2 * 6371 * math.asin(math.sqrt(math.sin((lb - la) / 2) ** 2 + math.cos(la) * math.cos(lb) * math.sin((lp - lo) / 2) ** 2))


def centre(city: str) -> tuple[float, float]:
    there = [(p["lat"], p["lng"]) for p in RESTAURANTS.values() if p["city"] == city]
    return tuple(sum(values) / len(there) for values in zip(*there, strict=True))


CENTRES = {city: centre(city) for city in CITIES}


def eta_of(dish: dict) -> int:
    place = RESTAURANTS[dish["restaurant_id"]]
    return dish["prep_minutes"] + math.ceil(km(CENTRES[place["city"]], (place["lat"], place["lng"])) / SPEED_KMH * 60)


def expected(profile: dict, wanted: dict, stage: str = "eligible") -> set[str]:
    """stage: "catalog" ignores everything but the city and the words, "open" adds what can be delivered."""
    query, kinds = wanted.get("query", ""), None
    if isinstance(correct := SPELLINGS.get(query, query), tuple):
        query, kinds = correct
    else:
        query = correct
    is_dish = any(named(query, name) for name in {dish["name"] for dish in DISHES.values()})
    found = set()
    for key, dish in DISHES.items():
        place = RESTAURANTS[dish["restaurant_id"]]
        if place["city"] != profile["city"] or (kinds and dish["veg_type"] not in kinds):
            continue
        if query and not named(query, dish["name"]) and (is_dish or not (named(query, place["name"]) or named(query, place["cuisine"]))):
            continue
        if wanted.get("cuisine", place["cuisine"]).lower() != place["cuisine"].lower():
            continue
        far = km(CENTRES[place["city"]], (place["lat"], place["lng"])) > RADIUS_KM
        if stage != "catalog" and (not place["is_open"] or far):
            continue
        if stage == "eligible" and not (
            eats(dish, profile["diet"])
            and eats(dish, wanted.get("diet", "nonveg"))
            and not {*profile["allergens"], *wanted.get("exclude_allergens", [])} & {*dish["allergens"]}
            and wanted.get("min_price", 0) <= dish["price"] <= wanted.get("max_price", 10**9)
            and wanted.get("min_spice", 0) <= dish["spice_level"] <= wanted.get("max_spice", 9)
            and place["rating"] >= wanted.get("min_rating", 0)
            and eta_of(dish) <= wanted.get("max_eta", 10**9)
        ):
            continue
        found.add(key)
    return found


def cases() -> list[tuple[str, dict, dict]]:
    """(group, profile, search)"""
    out = []

    def add(group: str, city: str, diet: str = "nonveg", allergens: tuple = (), **wanted) -> None:
        out.append((group, {"city": city, "diet": diet, "allergens": list(allergens)}, wanted))

    parts = sorted({word for name in NAMES for word in words(name)})
    every_allergen = sorted({a for dish in DISHES.values() for a in dish["allergens"]})
    for city in CITIES:
        for name in NAMES:
            add("exact dish name", city, query=name)
        for word in parts:
            add("one word of a name", city, query=word)
        for part in ("biry", "pan", "chick", "dos", "gul", "choco"):
            add("start of a word", city, query=part)
        for typed in SPELLINGS:
            add("other spelling", city, query=typed)
        for cuisine in CUISINES:
            add("cuisine filter", city, cuisine=cuisine)
            add("cuisine as words", city, query=cuisine)
        for place in [p for p in RESTAURANTS.values() if p["city"] == city]:
            add("restaurant name", city, query=place["name"])
        for diet in ("veg", "jain", "eggetarian", "nonveg"):
            for query in ("biryani", "dosa", "rice", "paneer"):
                add("diet", city, diet, query=query)
                add("diet in the search", city, query=query, diet=diet)
            add("diet", city, diet)
        for allergen in every_allergen:
            add("allergen", city, allergens=(allergen,))
            add("allergen in the search", city, query="masala", exclude_allergens=[allergen])
        for limit in (150, 300, 500):
            add("price", city, max_price=limit)
            add("price", city, query="biryani", max_price=limit)
            add("price", city, "veg", min_price=limit)
        for minutes in (30, 45):
            add("delivery time", city, max_eta=minutes)
        add("spice", city, min_spice=3)
        add("spice", city, max_spice=1)
        add("restaurant rating", city, min_rating=4)
        add("nothing of that name", city, query="pizza")
        add("everything together", city, "veg", ("peanut",), query="paneer", max_price=400, max_eta=60, min_spice=1)
    return out


class Client:
    """One user for each profile, over REST and over MCP."""

    def __init__(self, base: str) -> None:
        self.base, self.tokens, self.lock = base, {}, threading.Lock()
        self.web = httpx.Client(base_url=base, timeout=60, limits=httpx.Limits(max_connections=8))

    def token(self, profile: dict) -> str:
        key = json.dumps(profile, sort_keys=True)
        with self.lock:
            if key not in self.tokens:
                self.tokens[key] = self.web.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
        return self.tokens[key]

    def get(self, profile: dict, path: str, **params) -> dict:
        answer = self.web.get(path, params=params, headers={"Authorization": f"Bearer {self.token(profile)}"})
        return answer.raise_for_status().json()


def pages(read, size: int) -> tuple[list[tuple[dict, dict]], list[str]]:
    """Follow the pagination to its end. Also returns what is wrong with it."""
    pairs, seen, wrong, offset = [], [], [], 0
    while True:
        page = read(limit=size, offset=offset, dishes_per_restaurant=25)
        for item in page["items"]:
            seen.append(item["restaurant"]["id"])
            pairs += [(dish, item["restaurant"]) for dish in item["dishes"]]
            if item["matching_dishes"] != len(item["dishes"]):
                wrong.append("matching_dishes")
        offset += size
        if offset >= page["total"]:
            if len(seen) != page["total"] or len(set(seen)) != len(seen):
                wrong.append("total or repeated restaurant")
            return pairs, wrong


def check_rest(client: Client, case: tuple[str, dict, dict]) -> dict:
    group, profile, wanted = case
    pairs, wrong = pages(lambda **page: client.get(profile, "/api/restaurants", **wanted, **page), 7)
    found, right = {dish["id"] for dish, _ in pairs}, expected(profile, wanted)
    if len(found) != len(pairs):
        wrong.append("repeated dish")
    for dish, place in pairs:
        true = DISHES[dish["id"]]
        if any(dish[key] != true[key] for key in ("name", "veg_type", "jain_friendly", "price", "rating", "spice_level", "allergens")):
            wrong.append(f"facts of {dish['id']}")
        if dish["eta_minutes"] != eta_of(true) or not place["can_order"]:
            wrong.append(f"delivery of {dish['id']}")
    return {"group": group, "profile": profile, "search": wanted, "catalog": len(expected(profile, wanted, "catalog")),
            "open": len(expected(profile, wanted, "open")), "expected": len(right), "rest": len(found),
            "missing": sorted(right - found)[:5], "extra": sorted(found - right)[:5], "wrong": sorted(set(wrong))[:5]}  # fmt: skip


async def check_mcp(client: Client, rows: list[dict]) -> None:
    """The same searches with the official MCP client. One session for each user."""
    by_user = defaultdict(list)
    for row in rows:
        by_user[client.token(row["profile"])].append(row)

    async def one(token: str, mine: list[dict]) -> None:
        async with (
            httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=60) as web,
            streamable_http_client(f"{client.base}/mcp", http_client=web) as streams,
            ClientSession(streams[0], streams[1]) as session,
        ):
            await session.initialize()
            for row in mine:
                found, offset = set(), 0
                while True:
                    page = {"limit": 50, "offset": offset, "dishes_per_restaurant": 25}
                    data = (await session.call_tool("search_restaurants", row["search"] | page)).structured_content
                    found |= {dish["id"] for item in data["items"] for dish in item["dishes"]}
                    offset += 50
                    if offset >= data["total"]:
                        break
                row["mcp"] = len(found)
                if found != expected(row["profile"], row["search"]):
                    row["wrong"].append("mcp differs")

    users = list(by_user.items())
    for start in range(0, len(users), 6):
        await asyncio.gather(*(one(*user) for user in users[start : start + 6]))


def check_sorting(client: Client) -> list[str]:
    wrong = []
    for city in CITIES:
        profile = {"city": city, "diet": "nonveg", "allergens": []}
        for sort, figure in SORTS.items():
            for query in ("biryani", "dosa", "chicken", "gulab jamun"):
                pairs, _ = pages(lambda **page: client.get(profile, "/api/restaurants", query=query, sort=sort, **page), 3)
                by_place = defaultdict(list)
                for dish, _place in pairs:
                    by_place[dish["restaurant_id"] if "restaurant_id" in dish else _place["id"]].append(figure(dish, dish["eta_minutes"]))
                if any(values != sorted(values) for values in by_place.values()):
                    wrong.append(f"{city} {query} {sort}: dishes")
                if sort in ("price", "eta") and [v[0] for v in by_place.values()] != sorted(v[0] for v in by_place.values()):
                    wrong.append(f"{city} {query} {sort}: restaurants")
    return wrong


def check_menus(client: Client) -> tuple[int, list[str]]:
    wrong, read = [], 0
    for key, place in RESTAURANTS.items():
        profile = {"city": place["city"], "diet": "nonveg", "allergens": []}
        dishes, offset = [], 0
        while True:
            page = client.get(profile, f"/api/restaurants/{key}/menu", limit=10, offset=offset)
            dishes += [dish["id"] for dish in page["dishes"]]
            offset += 10
            if offset >= page["total"]:
                break
        read += len(dishes)
        if sorted(dishes) != sorted(d["id"] for d in DISHES.values() if d["restaurant_id"] == key):
            wrong.append(key)
        if page["restaurant"]["can_order"] != place["is_open"]:
            wrong.append(f"{key} can_order")
    return read, wrong


def check_database(url: str) -> dict:
    from sqlalchemy import create_engine, text

    with create_engine(url).connect() as db:
        dishes = {r.id: r for r in db.execute(text("select * from dishes"))}
        places = {r.id: r for r in db.execute(text("select * from restaurants"))}
        biryani = dict(db.execute(text(
            "select r.city, count(*) from dishes d join restaurants r on r.id = d.restaurant_id where d.name ilike '%biryani%' group by 1"
        )).all())  # fmt: skip
    keys = ("restaurant_id", "name", "veg_type", "jain_friendly", "spice_level", "price", "prep_minutes")
    differs = [k for k, d in DISHES.items() if k not in dishes or any(getattr(dishes[k], key) != d[key] for key in keys)
               or float(dishes[k].rating) != d["rating"] or sorted(dishes[k].allergens) != sorted(d["allergens"])]  # fmt: skip
    differs += [k for k, p in RESTAURANTS.items() if k not in places or any(getattr(places[k], key) != p[key] for key in ("name", "city", "cuisine", "is_open"))]
    return {"dishes": len(dishes), "restaurants": len(places), "differs": differs, "biryani": biryani}


def main() -> int:
    options = argparse.ArgumentParser()
    options.add_argument("--url")
    options.add_argument("--out")
    options.add_argument("--few", action="store_true", help="every eighth search, for a small server")
    given = options.parse_args()

    def run(base: str, database: str | None) -> dict:
        client = Client(base)
        chosen = cases()[:: 8 if given.few else 1]
        for _, profile, _ in chosen:
            client.token(profile)
        with ThreadPoolExecutor(4 if given.url else 8) as pool:
            rows = list(pool.map(lambda case: check_rest(client, case), chosen))
        asyncio.run(check_mcp(client, rows))
        sorting = check_sorting(client)
        read, menus = check_menus(client) if not given.few else (0, [])
        return {"database": check_database(database) if database else None, "searches": rows,
                "sorting": sorting, "menu_dishes_read": read, "menus": menus}  # fmt: skip

    if given.url:
        result = run(given.url, None)
    else:
        from controlled import temporary_twiggy  # noqa: PLC0415

        with temporary_twiggy() as stack:
            result = run(stack.base, stack.database_url)
    rows = result["searches"]
    bad = [row for row in rows if row["missing"] or row["extra"] or row["wrong"]]
    groups, failed = Counter(row["group"] for row in rows), Counter(row["group"] for row in bad)
    print(f"{'searches':26}{'checked':>8}{'wrong':>7}{'expected':>10}{'REST':>8}{'MCP':>8}")
    for group, number in groups.items():
        mine = [row for row in rows if row["group"] == group]
        print(f"{group:26}{number:8}{failed[group]:7}" + "".join(f"{sum(r[key] for r in mine):{n}}" for key, n in (("expected", 10), ("rest", 8), ("mcp", 8))))
    print("biryani, any diet:", {r["profile"]["city"]: (r["catalog"], r["open"], r["rest"], r["mcp"]) for r in rows if r["search"] == {"query": "biryani"} and r["profile"]["diet"] == "nonveg"}, "(catalog, open, REST, MCP)")
    print("database:", result["database"], "\nsorting:", result["sorting"] or "right", "\nmenus:", result["menu_dishes_read"], result["menus"] or "right")
    for row in bad[:12]:
        print("WRONG", {k: row[k] for k in ("group", "profile", "search", "expected", "rest", "missing", "extra", "wrong")})
    print(f"{len(rows)} searches, {len(bad)} wrong")
    if given.out:
        with open(given.out, "x") as file:
            json.dump(result, file, indent=1)
    broken = result["database"] and result["database"]["differs"]
    return 1 if bad or broken or result["sorting"] or result["menus"] else 0


if __name__ == "__main__":
    sys.exit(main())
