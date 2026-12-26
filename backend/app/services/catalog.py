"""Restaurant and menu discovery for one user.

SQL applies the simple filters. Safety rules, travel time and word matching run in
Python so that each has a single implementation; a city has only 500 dishes.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.guardrails.food import FoodRules
from app.models import Dish, Profile, Restaurant
from app.schemas.catalog import (
    DishDetailOut,
    DishFilters,
    DishOut,
    MenuFilters,
    MenuOut,
    RestaurantOut,
    SearchFilters,
    SearchItem,
    SearchOut,
)
from app.services.delivery import Delivery, delivery_point
from app.services.errors import NotFound


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


# Common spellings of dishes that the dataset writes in one way. No key is a word of the dataset.
SPELLINGS = {
    "biriyani": "biryani", "briyani": "biryani", "biriani": "biryani", "beryani": "biryani",
    "panner": "paneer", "panir": "paneer", "paner": "paneer",
    "dosai": "dosa", "dhosa": "dosa", "idly": "idli", "wada": "vada", "vadai": "vada",
    "chola": "chole", "chhole": "chole", "bhatura": "bhature", "bhatoore": "bhature",
}  # fmt: skip


_MISSPELLED = re.compile(rf"\b({'|'.join(SPELLINGS)})(s?)\b", re.IGNORECASE)


def respelled(text: str) -> str:
    """The text with the dataset's spelling, so that every check of a message reads the same dish."""
    return _MISSPELLED.sub(lambda match: SPELLINGS[match[1].lower()] + match[2], text)


def search_words(query: str) -> list[str]:
    """Split a query into words, dropping a simple plural "s" and unifying common spellings."""
    singular = (
        word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word
        for word in _words(query)
    )
    return [SPELLINGS.get(word, word) for word in singular]


# Words of a request that no dish, restaurant or cuisine of the dataset has in its name
_NO_NAMES = {"all", "any", "every", "some", "pure", "dish", "dishes", "option", "options", "item", "items"}
_KIND = re.compile(r"\b(non[\s-]*)?vegetarian\b|\bnon[\s-]*veg\b", re.IGNORECASE)


def wish_of(query: str) -> tuple[list[str], frozenset[str] | None]:
    """The words to find in names, and the kinds of dish if the query says "vegetarian" or "non-veg".

    No dish is called "vegetarian biryani". "Veg" stays a word: it is in names such as Veg Thali.
    This only narrows a search. The diet of the profile always applies as well."""
    kind = _KIND.search(query)
    rest = _KIND.sub(" ", query)
    words = [word for word in _words(rest) if word not in _NO_NAMES]
    kinds = frozenset({"veg"} if kind[0].lower() == "vegetarian" else {"nonveg"}) if kind else None
    return search_words(" ".join(words) if words or kind else query), kinds


def matches_words(wanted: list[str], text: str) -> bool:
    """True if every wanted word starts a word in the text. Numbers must match exactly."""
    present = _words(text)
    return all(
        any(word == want if want.isdigit() else word.startswith(want) for word in present)
        for want in wanted
    )


@dataclass(frozen=True)
class _Match:
    dish: Dish
    rank: int  # 0 if the query names the dish, 1 if it names the restaurant or cuisine
    eta: int | None


def _match_rank(wanted: list[str], dish: Dish, restaurant: Restaurant, names_a_dish: bool) -> int | None:
    """How well a dish fits the query, or None. All words must match in the same place, so
    that "paneer biryani" does not find Paneer Tikka from a restaurant called Biryani Hub.
    If the query names a dish, the desserts of "Biryani Express" are no answer either."""
    if matches_words(wanted, dish.name):
        return 0
    if names_a_dish:
        return None
    if matches_words(wanted, restaurant.name) or matches_words(wanted, restaurant.cuisine):
        return 1
    return None


def _names_a_dish(session: Session, wanted: list[str]) -> bool:
    """Whether any dish of the whole catalog is called that, in whatever city."""
    return bool(wanted) and any(
        matches_words(wanted, name) for name in session.scalars(select(Dish.name).distinct())
    )


def _dish_order(match: _Match, sort: str) -> tuple:
    dish = match.dish
    eta = (match.eta is None, match.eta or dish.prep_minutes)
    return {
        "relevance": (match.rank, -dish.rating, dish.price, dish.id),
        "rating": (-dish.rating, dish.id),
        "price": (dish.price, dish.id),
        "eta": (*eta, dish.id),
    }[sort]


def _restaurant_order(restaurant: Restaurant, first: _Match, sort: str) -> tuple:
    return {
        "relevance": (first.rank, -restaurant.rating, restaurant.id),
        "rating": (-restaurant.rating, restaurant.id),
        "price": (first.dish.price, restaurant.id),
        "eta": (first.eta is None, first.eta or 0, restaurant.id),
    }[sort]


def _with_dish_filters(statement: Select, filters: DishFilters) -> Select:
    if filters.max_price is not None:
        statement = statement.where(Dish.price <= filters.max_price)
    if filters.min_price is not None:
        statement = statement.where(Dish.price >= filters.min_price)
    if filters.min_spice is not None:
        statement = statement.where(Dish.spice_level >= filters.min_spice)
    if filters.max_spice is not None:
        statement = statement.where(Dish.spice_level <= filters.max_spice)
    return statement


def dish_eta(dish: Dish, delivery: Delivery) -> int | None:
    if delivery.travel_minutes is None:
        return None
    return dish.prep_minutes + delivery.travel_minutes


def _safe_matches(
    session: Session,
    rows: list[tuple[Dish, Restaurant]],
    deliveries: dict[str, Delivery],
    profile: Profile,
    filters: DishFilters,
) -> tuple[list[_Match], dict[str, Any]]:
    """Return the sorted matches, and how many others were hidden as unsafe and why."""
    rules = FoodRules.of(profile.diet, profile.allergens).tightened(
        filters.diet, filters.exclude_allergens
    )
    wanted, kinds = wish_of(filters.query or "")
    names_a_dish = _names_a_dish(session, wanted)
    matches, hidden = [], 0
    because: set[str] = set()
    for dish, restaurant in rows:
        eta = dish_eta(dish, deliveries[restaurant.id])
        rank = _match_rank(wanted, dish, restaurant, names_a_dish)
        if rank is None or (kinds and dish.veg_type not in kinds) or (
            filters.max_eta is not None and (eta is None or eta > filters.max_eta)
        ):
            continue
        if rules.allows(dish):
            matches.append(_Match(dish, rank, eta))
        else:
            hidden += 1
            because |= rules.allergens.intersection(dish.allergens)
            if "conflicts_with_diet" in rules.conflicts(dish):
                because.add(rules.diet)
    matches.sort(key=lambda match: _dish_order(match, filters.sort))
    return matches, {"hidden_by_diet_or_allergens": hidden, "hidden_because": sorted(because)}


def dish_out(dish: Dish, eta: int | None, profile: Profile) -> DishOut:
    budget = profile.default_budget
    return DishOut(
        id=dish.id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens,
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        eta_minutes=eta,
        over_default_budget=budget is not None and dish.price > budget,
    )


def restaurant_out(restaurant: Restaurant, delivery: Delivery) -> RestaurantOut:
    distance = delivery.distance_km
    return RestaurantOut(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        price_band=restaurant.price_band,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        distance_km=None if distance is None else round(distance, 1),
        can_order=not delivery.unavailable_reasons,
        unavailable_reasons=list(delivery.unavailable_reasons),
    )


def _deliverable(delivery: Delivery) -> bool:
    return "outside_delivery_area" not in delivery.unavailable_reasons


def search_restaurants(session: Session, profile: Profile, filters: SearchFilters) -> SearchOut:
    """Find restaurants that deliver to the user and have at least one matching safe dish."""
    point = delivery_point(session, profile)
    statement = select(Dish, Restaurant).join(Restaurant).where(Restaurant.city == profile.city)
    if not filters.include_closed:
        statement = statement.where(Restaurant.is_open)
    if filters.cuisine is not None:
        statement = statement.where(func.lower(Restaurant.cuisine) == filters.cuisine.lower())
    if filters.min_rating is not None:
        statement = statement.where(Restaurant.rating >= filters.min_rating)
    rows = [tuple(row) for row in session.execute(_with_dish_filters(statement, filters))]

    restaurants = {restaurant.id: restaurant for _, restaurant in rows}
    deliveries = {key: point.delivery_from(place) for key, place in restaurants.items()}
    rows = [row for row in rows if _deliverable(deliveries[row[1].id])]
    matches, hidden = _safe_matches(session, rows, deliveries, profile, filters)

    groups: dict[str, list[_Match]] = defaultdict(list)
    for match in matches:
        groups[match.dish.restaurant_id].append(match)
    ordered = sorted(
        groups, key=lambda key: _restaurant_order(restaurants[key], groups[key][0], filters.sort)
    )
    return SearchOut(
        items=[
            SearchItem(
                restaurant=restaurant_out(restaurants[key], deliveries[key]),
                matching_dishes=len(groups[key]),
                dishes=[
                    dish_out(match.dish, match.eta, profile)
                    for match in groups[key][: filters.dishes_per_restaurant]
                ],
            )
            for key in ordered[filters.offset : filters.offset + filters.limit]
        ],
        total=len(ordered),
        limit=filters.limit,
        offset=filters.offset,
        **hidden,
        eta_from=point.source,
    )


def get_menu(
    session: Session, profile: Profile, restaurant_id: str, filters: MenuFilters
) -> MenuOut:
    """Read a menu. Closed or distant restaurants are shown, marked as not orderable."""
    restaurant = find_record(session, Restaurant, r"R[0-9]{3}", restaurant_id)
    point = delivery_point(session, profile)
    delivery = point.delivery_from(restaurant)
    statement = select(Dish).where(Dish.restaurant_id == restaurant.id)
    if filters.min_rating is not None:
        statement = statement.where(Dish.rating >= filters.min_rating)
    dishes = session.scalars(_with_dish_filters(statement, filters))
    matches, hidden = _safe_matches(
        session, [(dish, restaurant) for dish in dishes], {restaurant.id: delivery}, profile, filters
    )
    return MenuOut(
        restaurant=restaurant_out(restaurant, delivery),
        dishes=[
            dish_out(match.dish, match.eta, profile)
            for match in matches[filters.offset : filters.offset + filters.limit]
        ],
        total=len(matches),
        limit=filters.limit,
        offset=filters.offset,
        **hidden,
        eta_from=point.source,
    )


def get_dish(session: Session, profile: Profile, dish_id: str) -> DishDetailOut:
    """Look up one dish, with every reason this user cannot order it."""
    dish = find_record(session, Dish, r"D[0-9]{4}", dish_id)
    restaurant = session.get_one(Restaurant, dish.restaurant_id)
    delivery = delivery_point(session, profile).delivery_from(restaurant)
    rules = FoodRules.of(profile.diet, profile.allergens)
    reasons = [*delivery.unavailable_reasons, *rules.conflicts(dish)]
    return DishDetailOut(
        dish=dish_out(dish, dish_eta(dish, delivery), profile),
        restaurant=restaurant_out(restaurant, delivery),
        available=not reasons,
        unavailable_reasons=reasons,
    )


def find_record[T: (Restaurant, Dish)](
    session: Session, model: type[T], id_pattern: str, record_id: str
) -> T:
    # Checking the format first keeps characters PostgreSQL cannot store out of the query.
    record = session.get(model, record_id) if re.fullmatch(id_pattern, record_id) else None
    if record is None:
        raise NotFound(f"{model.__name__} not found")
    return record
