"""What is true according to the dataset files. Nothing here comes from the app being tested."""

import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data" / "twiggy_genie_v1"
DISHES = {dish["id"]: dish for dish in json.loads((DATA / "dishes.json").read_text())}
RESTAURANTS = {r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text())}
INTENTS = json.loads((DATA / "intents.json").read_text())
DIETS = {"veg": {"veg"}, "jain": {"veg"}, "eggetarian": {"veg", "egg"},
         "nonveg": {"veg", "egg", "nonveg"}}  # fmt: skip


def eats(dish: dict, diet: str) -> bool:
    return dish["veg_type"] in DIETS[diet] and (diet != "jain" or dish["jain_friendly"])


def allowed(dish: dict, profile: dict, rules: dict) -> bool:
    """Whether the profile, and what the user has said since, permit this dish."""
    avoid = {*profile["allergens"], *rules.get("avoid", [])}
    return (
        eats(dish, profile["diet"])
        and eats(dish, rules.get("diet", "nonveg"))
        and not avoid & set(dish["allergens"])
    )


def orderable(dish: dict, city: str) -> bool:
    place = RESTAURANTS[dish["restaurant_id"]]
    return place["city"] == city and place["is_open"]


def fits(dish: dict, want: dict, menu: list[dict], eta: int | None = None) -> bool:
    """Whether a dish is what the scenario wants. menu is needed for cheapest and best_rated."""
    place = RESTAURANTS[dish["restaurant_id"]]
    plain = {key: value for key, value in want.items() if key not in ("cheapest", "best_rated")}
    tests = {
        "name": lambda v: re.search(rf"\b{v}\b", dish["name"], re.IGNORECASE),
        "cuisine": lambda v: place["cuisine"] == v,
        "restaurant": lambda v: place["id"] == v,
        "veg_type": lambda v: dish["veg_type"] in v,
        "jain": lambda v: dish["jain_friendly"] == v,
        "contains": lambda v: v in dish["allergens"],
        "without": lambda v: not set(v) & set(dish["allergens"]),
        "max_price": lambda v: dish["price"] <= v,
        "min_price": lambda v: dish["price"] >= v,
        "max_spice": lambda v: dish["spice_level"] <= v,
        "min_spice": lambda v: dish["spice_level"] >= v,
        "max_eta": lambda v: eta is None or eta <= v,
    }
    if not all(tests[key](value) for key, value in plain.items()):
        return False
    same = [other for other in menu if fits(other, plain, [])] if len(plain) < len(want) else []
    if want.get("cheapest") and dish["price"] > min(other["price"] for other in same):
        return False
    return not (want.get("best_rated") and dish["rating"] < max(o["rating"] for o in same))
