"""One search, the same answer everywhere: dataset, catalog, MCP and chat.

Found with "Show me all vegetarian biryani under ₹500": the dataset has 350 biryanis, but only in
Chennai, Hyderabad and Mumbai. "Vegetarian biryani" found none of them, and in other cities
"biryani" found the desserts of a restaurant called Biryani Express.
"""

import json
from pathlib import Path

import pytest
from test_agent import base_url, diner, model  # noqa: F401
from test_mcp import assistant  # noqa: F401

from app.services.catalog import wish_of

pytestmark = pytest.mark.usefixtures("catalog")

DATA = Path(__file__).resolve().parent.parent / "data" / "twiggy_genie_v1"
DISHES = json.loads((DATA / "dishes.json").read_text())
PLACES = {place["id"]: place for place in json.loads((DATA / "restaurants.json").read_text())}
WIDE = "limit=50&dishes_per_restaurant=25"
QUESTION = "Show me all vegetarian biryani under ₹500."


def in_dataset(city, word, kinds=("veg", "egg", "nonveg"), most=10**6):
    return {
        dish["id"]
        for dish in DISHES
        if word in dish["name"].lower()
        and dish["veg_type"] in kinds
        and dish["price"] <= most
        and PLACES[dish["restaurant_id"]]["city"] == city
        and PLACES[dish["restaurant_id"]]["is_open"]
    }


def searched(user, **filters):
    more = "".join(f"&{key}={value}" for key, value in filters.items())
    page = user.request("GET", f"/api/restaurants?{WIDE}{more}")
    return {dish["id"] for item in page["items"] for dish in item["dishes"]}, page


@pytest.mark.parametrize("query", ["biryani", "vegetarian biryani", "all vegetarian biryani dishes", "Biryanis", "biriyani"])
def test_every_vegetarian_biryani_in_mumbai_is_found(shopper, query):
    expected = in_dataset("Mumbai", "biryani", ("veg",), 500)
    assert len(expected) == 37
    found, page = searched(shopper(diet="veg", city="Mumbai", budget=500), query=query, max_price=500)
    assert found == expected and page["total"] == 4


@pytest.mark.parametrize("city", ["Mumbai", "Hyderabad", "Chennai", "Bengaluru", "Delhi", "Pune"])
@pytest.mark.parametrize("word", ["biryani", "dosa"])
def test_the_name_of_a_restaurant_is_no_dish(shopper, city, word):
    found, _ = searched(shopper(city=city), query=word)
    assert found <= in_dataset(city, word)
    if word == "biryani":
        assert found == in_dataset(city, word)
        assert bool(found) == (city in ("Mumbai", "Hyderabad", "Chennai"))


def test_a_restaurant_is_still_found_by_its_name(shopper):
    user = shopper()
    for name in ("Biryani Express", "Biryani Express 31", "biryani express 31"):
        _, page = searched(user, query=name)
        assert [item["restaurant"]["id"] for item in page["items"]] == ["R031"]
    _, page = searched(user, query="desserts")
    assert page["items"] and all(item["restaurant"]["cuisine"] == "Desserts" for item in page["items"])
    menu = user.request("GET", "/api/restaurants/R031/menu?query=biryani")
    assert menu["total"] == 0 and menu["hidden_by_diet_or_allergens"] == 0
    assert user.request("GET", "/api/restaurants/R031/menu")["total"] > 0


@pytest.mark.parametrize(
    ("query", "words", "kinds"),
    [
        ("vegetarian biryani", ["biryani"], {"veg"}),
        ("Pure vegetarian biryani", ["biryani"], {"veg"}),
        ("non veg biryani", ["biryani"], {"nonveg"}),
        ("Non-Vegetarian Biryani", ["biryani"], {"nonveg"}),
        ("nonveg biryani", ["biryani"], {"nonveg"}),
        ("all biryani dishes", ["biryani"], None),
        ("Veg Dum Biryani", ["veg", "dum", "biryani"], None),
        ("dishes", ["dishe"], None),
        ("street food", ["street", "food"], None),
        ("vegetarian", [], {"veg"}),
        ("", [], None),
    ],
)
def test_a_diet_in_the_query_is_read_as_a_diet(query, words, kinds):
    assert wish_of(query) == (words, frozenset(kinds) if kinds else None)


def test_a_diet_in_the_query_only_narrows(shopper):
    strict = shopper(diet="veg", city="Mumbai")
    found, page = searched(strict, query="non veg biryani")
    assert not found and page["hidden_by_diet_or_allergens"] and page["hidden_because"] == ["veg"]
    anything = shopper(diet="nonveg", city="Mumbai")
    assert searched(anything, query="non veg biryani")[0] == in_dataset("Mumbai", "biryani", ("nonveg",))
    assert searched(anything, query="vegetarian biryani")[0] == in_dataset("Mumbai", "biryani", ("veg",))
    # An allergy counts as before.
    careful = shopper(diet="nonveg", city="Mumbai", allergens=["dairy"])
    dairy = {dish["id"] for dish in DISHES if "dairy" in dish["allergens"]}
    assert searched(careful, query="vegetarian biryani")[0] == in_dataset("Mumbai", "biryani", ("veg",)) - dairy


# In the chat


def test_the_chat_shows_them_and_says_how_many_there_are(diner):  # noqa: F811
    user = diner(diet="veg", city="Mumbai", budget=500)
    search = [("search_restaurants", {"cuisine": "Biryani", "diet": "veg", "max_price": 500})]
    reply = user.say(QUESTION, search, "Which one would you like?")
    assert len(reply["dishes"]) == 6 and "6 of 37" in reply["text"]
    assert {one["dish"]["id"] for one in reply["dishes"]} <= in_dataset("Mumbai", "biryani", ("veg",), 500)
    assert "of 37" not in user.say("vegetarian biryani under 500", search, "Which one?")["text"]


def test_all_of_them_are_counted_in_more_than_five_restaurants(diner):  # noqa: F811
    user = diner(city="Mumbai")
    everything = sum(PLACES[d["restaurant_id"]]["city"] == "Mumbai" and PLACES[d["restaurant_id"]]["is_open"] and d["price"] <= 300 for d in DISHES)
    reply = user.say("show me all dishes under 300", [("search_restaurants", {"max_price": 300})], "Which one?")
    assert f"6 of {everything}" in reply["text"]


@pytest.mark.parametrize("arguments", [{"query": "biryani"}, {"cuisine": "Biryani"}, {"query": "vegetarian biryani"}])
def test_where_nobody_sells_it_the_city_is_named(diner, arguments):  # noqa: F811
    user = diner(diet="veg", city="Bengaluru", budget=500)
    reply = user.say(QUESTION, [("search_restaurants", arguments | {"max_price": 500})], "Biryani Express 31 has biryani!")
    text = reply["text"]
    assert "not available in Bengaluru: no restaurant that delivers to you sells it" in text
    assert "other cities" in text and "Profile page" in text
    # The desserts of "Biryani Express" look like an answer to the question.
    assert reply["dishes"] and not any("Biryani" in one["restaurant"]["name"] for one in reply["dishes"])
    # Nobody sells sushi anywhere, so another city would not help.
    assert "other cities" not in user.say("sushi please", [("search_restaurants", {"query": "sushi"})], "No.")["text"]


def test_mcp_and_the_rest_api_give_the_same_dishes(assistant):  # noqa: F811
    user = assistant(diet="veg", city="Mumbai", budget=500)
    headers = {"Authorization": f"Bearer {user.token}"}
    for query in ("biryani", "vegetarian biryani", "dosa"):
        filters = {"query": query, "max_price": 500, "limit": 50, "dishes_per_restaurant": 25}
        by_mcp = user.call("search_restaurants", **filters)
        assert by_mcp == user.http.get("/api/restaurants", params=filters, headers=headers).json()
        found = {dish["id"] for item in by_mcp["items"] for dish in item["dishes"]}
        assert found == in_dataset("Mumbai", query.split()[-1], ("veg",), 500)
    elsewhere = assistant(diet="veg", city="Bengaluru", budget=500)
    assert elsewhere.call("search_restaurants", query="biryani")["items"] == []
    assert elsewhere.call("get_menu", restaurant_id="R031", query="biryani")["dishes"] == []
