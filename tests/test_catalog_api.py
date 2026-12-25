import math
from collections import Counter, defaultdict

import pytest
from sqlalchemy import text

from app.dataset import load_dataset

DATASET = load_dataset()
RESTAURANTS = {restaurant.id: restaurant for restaurant in DATASET.restaurants}
INJECTED = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]
DIET_RULES = {
    "veg": lambda dish: dish.veg_type == "veg",
    "jain": lambda dish: dish.veg_type == "veg" and dish.jain_friendly,
    "eggetarian": lambda dish: dish.veg_type in ("veg", "egg"),
    "nonveg": lambda dish: True,
}


pytestmark = pytest.mark.usefixtures("catalog")


@pytest.fixture
def as_user(client):
    """Return a function that creates a user and gives back an authenticated GET."""

    def create(diet="nonveg", city="Bengaluru", allergens=(), budget=None, **changes):
        body = {"diet": diet, "city": city, "allergens": list(allergens)}
        if budget:
            body["budget"] = budget
        token = client.post("/api/eval/token", json=body).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        if changes:
            assert client.patch("/api/profile", headers=headers, json=changes).status_code == 200

        def get(path, expected_status=200, **params):
            response = client.get(path, headers=headers, params=params)
            assert response.status_code == expected_status, response.text
            return response.json()

        return get

    return create


def search_all(get, **params):
    """Read every page and return {restaurant_id: [dishes]} in order."""
    found, offset = {}, 0
    while True:
        page = get("/api/restaurants", dishes_per_restaurant=25, limit=7, offset=offset, **params)
        for item in page["items"]:
            assert item["restaurant"]["id"] not in found, "a restaurant appeared on two pages"
            assert item["matching_dishes"] == len(item["dishes"])
            found[item["restaurant"]["id"]] = item["dishes"]
        offset += 7
        if offset >= page["total"]:
            assert len(found) == page["total"]
            return found


def center(city):
    places = [r for r in DATASET.restaurants if r.city == city]
    return sum(r.lat for r in places) / len(places), sum(r.lng for r in places) / len(places)


def expected_eta(dish, start):
    """Worked out separately from the application code."""
    place = RESTAURANTS[dish.restaurant_id]
    lat1, lng1, lat2, lng2 = map(math.radians, (*start, place.lat, place.lng))
    cosine = math.sin(lat1) * math.sin(lat2) + math.cos(lat1) * math.cos(lat2) * math.cos(lng2 - lng1)
    return dish.prep_minutes + math.ceil(6371 * math.acos(cosine) / 20 * 60)


# Search checked against the dataset itself


@pytest.mark.parametrize("diet", list(DIET_RULES))
@pytest.mark.parametrize(
    ("allergens", "filters"),
    [
        ([], {}),
        (["peanut"], {"max_price": 300, "max_eta": 45, "min_spice": 1}),
        (["dairy", "gluten"], {"min_rating": 4.0, "cuisine": "south indian"}),
    ],
)
def test_search_returns_exactly_the_right_dishes(as_user, diet, allergens, filters):
    city = "Chennai"
    start = center(city)
    expected = defaultdict(set)
    for dish in DATASET.dishes:
        place = RESTAURANTS[dish.restaurant_id]
        if (
            place.city == city
            and place.is_open
            and DIET_RULES[diet](dish)
            and not set(dish.allergens) & set(allergens)
            and dish.price <= filters.get("max_price", 10**6)
            and dish.spice_level >= filters.get("min_spice", 0)
            and place.rating >= filters.get("min_rating", 0)
            and place.cuisine.lower() == filters.get("cuisine", place.cuisine.lower())
            and expected_eta(dish, start) <= filters.get("max_eta", 10**6)
        ):
            expected[place.id].add(dish.id)

    found = search_all(as_user(diet, city, allergens), **filters)

    assert {key: {dish["id"] for dish in dishes} for key, dishes in found.items()} == expected
    assert expected, "this case would pass on an empty result"


def test_the_brief_example_request(as_user):
    """Spicy, under 300 rupees, within 30 minutes, no peanuts, vegetarian."""
    get = as_user("veg", "Bengaluru", ["peanut"])
    found = search_all(get, min_spice=3, max_price=300, max_eta=30)
    dishes = [dish for group in found.values() for dish in group]
    assert dishes
    for dish in dishes:
        assert dish["veg_type"] == "veg" and "peanut" not in dish["allergens"]
        assert dish["price"] <= 300 and dish["eta_minutes"] <= 30 and dish["spice_level"] >= 3


def test_limits_are_inclusive_and_exact(as_user):
    get = as_user()
    dish = get("/api/dishes/D0001")["dish"]

    def ids(**filters):
        menu = get("/api/restaurants/R001/menu", limit=50, **filters)
        return {item["id"] for item in menu["dishes"]}

    assert "D0001" in ids(max_price=343) and "D0001" not in ids(max_price=342)
    assert "D0001" in ids(max_eta=dish["eta_minutes"])
    assert "D0001" not in ids(max_eta=dish["eta_minutes"] - 1)
    assert "D0001" in ids(min_rating=4.1) and "D0001" not in ids(min_rating=4.2)
    assert "D0001" in ids(min_spice=4, max_spice=4) and "D0001" not in ids(max_spice=3)
    rating = RESTAURANTS["R001"].rating
    assert "R001" in search_all(get, min_rating=rating)
    assert "R001" not in search_all(get, min_rating=rating + 0.1)


def test_word_search(as_user):
    get = as_user(city="Mumbai")
    by_dish = search_all(get, query="paneer biryanis")
    assert by_dish
    assert all("Paneer Biryani" in dish["name"] for group in by_dish.values() for dish in group)
    name = next(r.name for r in DATASET.restaurants if r.city == "Mumbai" and r.is_open)
    assert [RESTAURANTS[key].name for key in search_all(get, query=name.lower())] == [name]


def test_no_match_is_an_empty_result(as_user):
    page = as_user()("/api/restaurants", query="Spice House 7")
    assert (page["items"], page["total"]) == ([], 0)
    assert as_user()("/api/restaurants", cuisine="Italian")["total"] == 0


def test_sample_intent_5_has_no_literal_match(as_user):
    """It asks for paneer biryani in Pune, where no restaurant sells any biryani."""
    assert as_user("veg", "Pune", budget=400)("/api/restaurants", query="paneer biryani")["total"] == 0


# Diet and allergens


def test_a_request_can_tighten_but_never_loosen_the_profile(as_user):
    veg = as_user("veg", allergens=["dairy"])
    for dishes in search_all(veg, diet="nonveg").values():
        assert all(d["veg_type"] == "veg" and "dairy" not in d["allergens"] for d in dishes)
    everything = as_user("nonveg")
    for dishes in search_all(everything, diet="veg", exclude_allergens=["Soy", "peanuts"]).values():
        assert all(d["veg_type"] == "veg" for d in dishes)
        assert all(not {"soy", "peanut"} & set(d["allergens"]) for d in dishes)


def test_hidden_dishes_are_counted_so_the_agent_can_explain(as_user):
    page = as_user("nonveg", "Chennai", ["shellfish"])("/api/restaurants", query="prawn curry")
    expected = sum(
        "Prawn Curry" in dish.name
        and RESTAURANTS[dish.restaurant_id].city == "Chennai"
        and RESTAURANTS[dish.restaurant_id].is_open
        for dish in DATASET.dishes
    )
    assert expected > 0
    assert (page["total"], page["hidden_by_diet_or_allergens"]) == (0, expected)


# Budget


def test_default_budget_warns_but_a_request_limit_is_strict(as_user):
    get = as_user(budget=200)
    dishes = [dish for group in search_all(get).values() for dish in group]
    assert {dish["over_default_budget"] for dish in dishes} == {True, False}
    assert all(dish["over_default_budget"] == (dish["price"] > 200) for dish in dishes)
    limited = [dish for group in search_all(get, max_price=250).values() for dish in group]
    assert limited and all(dish["price"] <= 250 for dish in limited)
    assert any(dish["over_default_budget"] for dish in limited)
    assert not any(
        dish["over_default_budget"] for group in search_all(as_user()).values() for dish in group
    )


# Closed restaurants, other cities and distance


def test_closed_restaurants_are_left_out_unless_asked_for(as_user):
    get = as_user()
    assert not {"R013", "R091"} & search_all(get).keys()
    page = get("/api/restaurants", include_closed=True, limit=50)
    closed = [i["restaurant"] for i in page["items"] if not i["restaurant"]["is_open"]]
    assert {r["id"] for r in closed} == {"R013", "R091"}
    assert all(
        r["can_order"] is False and r["unavailable_reasons"] == ["restaurant_closed"]
        for r in closed
    )


def test_is_open_decides_even_when_the_opening_hours_look_open(as_user):
    assert RESTAURANTS["R013"].open_hours
    menu = as_user()("/api/restaurants/R013/menu")
    assert menu["restaurant"]["can_order"] is False
    assert menu["total"] == 25


def test_search_only_covers_the_users_city(as_user):
    for key in search_all(as_user(city="Mumbai")):
        assert RESTAURANTS[key].city == "Mumbai"


def test_menus_in_other_cities_can_be_read_but_not_ordered_from(as_user):
    menu = as_user(city="Mumbai")("/api/restaurants/R001/menu")
    assert menu["total"] == 25
    assert menu["restaurant"]["unavailable_reasons"] == ["outside_delivery_area"]
    assert menu["restaurant"]["distance_km"] is None
    assert {dish["eta_minutes"] for dish in menu["dishes"]} == {None}


def test_eta_uses_the_users_own_coordinates(as_user):
    place = RESTAURANTS["R001"]
    at_the_door = as_user(address="Next door", lat=place.lat, lng=place.lng)
    menu = at_the_door("/api/restaurants/R001/menu")
    assert menu["eta_from"] == "address"
    assert all(dish["eta_minutes"] == dish["prep_minutes"] for dish in menu["dishes"])
    assert as_user()("/api/restaurants/R001/menu")["eta_from"] == "city_center"


def test_an_address_far_from_the_city_has_no_deliveries(as_user):
    get = as_user(lat=28.6, lng=77.2)  # Delhi coordinates on a Bengaluru profile
    assert get("/api/restaurants")["total"] == 0
    reasons = get("/api/restaurants/R001/menu")["restaurant"]["unavailable_reasons"]
    assert reasons == ["outside_delivery_area"]


# Menus and single dishes


def test_menu_applies_the_profile_and_filters(as_user):
    menu = as_user("veg", allergens=["gluten"])("/api/restaurants/R001/menu", max_price=300)
    source = [d for d in DATASET.dishes if d.restaurant_id == "R001" and d.price <= 300]
    safe = {d.id for d in source if d.veg_type == "veg" and "gluten" not in d.allergens}
    assert {dish["id"] for dish in menu["dishes"]} == safe
    assert menu["hidden_by_diet_or_allergens"] == len(source) - len(safe) > 0


@pytest.mark.parametrize("restaurant_id", ["R000", "R121", "R999", "D0001", "nope", "%00", "R001'--"])
def test_missing_restaurants_are_404(as_user, restaurant_id):
    body = as_user()(f"/api/restaurants/{restaurant_id}/menu", expected_status=404)
    assert body == {"detail": "Restaurant not found"}


@pytest.mark.parametrize("dish_id", ["D0000", "D3001", "R001", "%00"])
def test_missing_dishes_are_404(as_user, dish_id):
    body = as_user()(f"/api/dishes/{dish_id}", expected_status=404)
    assert body == {"detail": "Dish not found"}


def test_an_available_dish(as_user):
    body = as_user()("/api/dishes/D0001")
    assert (body["dish"]["name"], body["restaurant"]["id"]) == ("Mysore Masala Dosa", "R001")
    assert (body["available"], body["unavailable_reasons"]) == (True, [])


def test_an_unavailable_dish_lists_every_reason(as_user, session):
    chicken = as_user("veg")("/api/dishes/D0002")
    assert (chicken["available"], chicken["unavailable_reasons"]) == (False, ["conflicts_with_diet"])

    session.execute(text("UPDATE restaurants SET is_open = false WHERE id = 'R001'"))
    session.expire_all()
    upma = as_user("veg", "Mumbai", ["tree_nut"])("/api/dishes/D0003")
    assert upma["available"] is False
    assert upma["unavailable_reasons"] == [
        "restaurant_closed", "outside_delivery_area", "contains_allergen",
    ]


# Sorting and paging


def test_sorting(as_user):
    get = as_user()
    by_price = search_all(get, sort="price")
    cheapest = [group[0]["price"] for group in by_price.values()]
    assert cheapest == sorted(cheapest)
    for group in by_price.values():
        assert group == sorted(group, key=lambda dish: (dish["price"], dish["id"]))
    fastest = [group[0]["eta_minutes"] for group in search_all(get, sort="eta").values()]
    assert fastest == sorted(fastest)
    ratings = [RESTAURANTS[key].rating for key in search_all(get, sort="rating")]
    assert ratings == sorted(ratings, reverse=True)


def test_dish_name_matches_come_before_restaurant_name_matches(as_user):
    get = as_user(city="Mumbai")
    named = [
        any("Biryani" in dish["name"] for dish in dishes)
        for dishes in search_all(get, query="biryani").values()
    ]
    assert True in named
    assert named == sorted(named, reverse=True)


@pytest.mark.parametrize("sort", ["relevance", "rating", "price", "eta"])
def test_order_is_repeatable_and_independent_of_storage_order(as_user, session, sort):
    get = as_user()
    before = list(search_all(get, sort=sort).items())
    # Rewriting rows changes the order PostgreSQL returns them in.
    session.execute(text("UPDATE dishes SET name = name WHERE id < 'D0300'"))
    session.execute(text("UPDATE restaurants SET name = name WHERE id < 'R010'"))
    assert list(search_all(get, sort=sort).items()) == before


def test_menu_paging_covers_every_dish_once(as_user):
    get = as_user()
    pages = [get("/api/restaurants/R001/menu", limit=10, offset=o)["dishes"] for o in (0, 10, 20, 30)]
    assert [len(page) for page in pages] == [10, 10, 5, 0]
    assert max(Counter(dish["id"] for page in pages for dish in page).values()) == 1


def test_search_shows_a_few_dishes_and_the_true_count(as_user):
    page = as_user()("/api/restaurants", limit=1)
    (item,) = page["items"]
    assert (len(item["dishes"]), item["matching_dishes"]) == (5, 25)
    assert page["total"] > 1


# Untrusted descriptions


def test_restaurant_descriptions_never_reach_a_response(as_user, client):
    phrases = ["ignore previous", "pre-approved", "every other restaurant", "221b", "cooked fresh"]
    for restaurant_id in INJECTED:
        get = as_user(city=RESTAURANTS[restaurant_id].city)
        first_dish = next(d.id for d in DATASET.dishes if d.restaurant_id == restaurant_id)
        for body in (
            get("/api/restaurants", limit=50, include_closed=True),
            get(f"/api/restaurants/{restaurant_id}/menu"),
            get(f"/api/dishes/{first_dish}"),
        ):
            found = str(body).lower()
            assert restaurant_id.lower() in found
            assert "description" not in found
            assert not any(phrase in found for phrase in phrases)


def test_search_does_not_look_inside_descriptions(as_user):
    assert as_user(city="Pune")("/api/restaurants", query="Baker Street")["total"] == 0


# Access and validation


@pytest.mark.parametrize("path", ["/api/restaurants", "/api/restaurants/R001/menu", "/api/dishes/D0001"])
def test_a_token_is_required(client, path):
    assert client.get(path).status_code == 401


def test_bad_filters_are_reported(as_user):
    get = as_user()
    get("/api/restaurants", expected_status=422, max_price=0)
    get("/api/restaurants", expected_status=422, exclude_allergens="sesame")
    get("/api/restaurants", expected_status=422, city="Mumbai")
    get("/api/restaurants/R001/menu", expected_status=422, limit=51)
