"""Every dish that fits can be reached in the chat, a few at a time, and "the cheapest" is of all of them."""

import json
import re
import sys
from pathlib import Path

import pytest
from test_agent import PREVIEW, add, base_url, diner, model  # noqa: F401
from test_order_words import down  # noqa: F401

from app.agent.order_words import order_command

# The expectation comes from the dataset files, not from the app.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals" / "qa"))
from check_catalog import DISHES, RESTAURANTS, eta_of, expected  # noqa: E402

pytestmark = pytest.mark.usefixtures("catalog")


def search(**arguments):
    return [("search_restaurants", arguments)]


def ids(reply):
    return [one["dish"]["id"] for one in reply["dishes"]]


def all_pages(user, first, more="show me more"):
    seen, reply = ids(first), first
    for _ in range(60):
        reply = user.say(more)
        assert reply["error"] is None and reply["model_use"]["calls"] == 0  # It needs no language model.
        if not reply["dishes"]:
            return seen, reply
        assert not set(ids(reply)) & set(seen), "a dish was shown twice"
        assert len(reply["dishes"]) <= 15
        seen += ids(reply)
    raise AssertionError("the pages never end")


@pytest.mark.parametrize("arguments", [{"cuisine": "Biryani"}, {"query": "biryani"}, {"query": "vegetarian biryani", "max_price": 500}])
def test_show_me_more_reaches_all_37(diner, down, arguments):  # noqa: F811
    user = diner(diet="veg", city="Mumbai", budget=500)
    first = user.say("show me biryani", search(**arguments), "Which one?")
    assert len(first["dishes"]) == 6 and '6 of 37 matching dishes. Say "show me more"' in first["text"]
    down()
    second = user.say("show me more")
    assert len(second["dishes"]) == 6 and "12 of 37" in second["text"]
    assert second["awaiting"] is None and not user.cart()["items"]
    seen, last = all_pages(user, second)
    assert {*ids(first), *seen} == expected({"city": "Mumbai", "diet": "veg", "allergens": []}, {"query": "biryani"})
    assert "all 37" in last["text"]


def test_the_limits_of_the_search_and_the_profile_stay(diner):  # noqa: F811
    profile = {"city": "Chennai", "diet": "nonveg", "allergens": ["dairy"]}
    user = diner(**profile)
    first = user.say("biryani under 300 a dish", search(query="biryani", max_price=300), "Which one?")
    seen, _ = all_pages(user, first)
    assert set(seen) == expected(profile, {"query": "biryani", "max_price": 300})
    assert all("dairy" not in DISHES[key]["allergens"] and DISHES[key]["price"] <= 300 for key in seen)


def test_an_allergy_stated_in_between_counts_for_the_next_page(diner):  # noqa: F811
    user = diner(city="Mumbai")
    user.say("show me biryani", search(query="biryani"), "Which one?")
    user.model.reading = {"quotes": ["allergic to dairy"], "avoid": ["dairy"], "reason": "health"}
    user.say("my friend is allergic to dairy", "Okay.")
    user.model.reading = {}
    more = user.say("show me more")
    assert more["dishes"] and all("dairy" not in DISHES[key]["allergens"] for key in ids(more))


def test_nothing_more_is_shown_while_an_allergy_cannot_be_checked(diner):  # noqa: F811
    user = diner(city="Mumbai")
    user.say("show me biryani", search(query="biryani"), "Which one?")
    user.say("my friend is allergic to sesame", "Okay.")
    assert user.say("show me more", search(query="biryani"), "Here.")["dishes"] == []


def test_the_whole_menu_of_a_restaurant_can_be_read(diner):  # noqa: F811
    user = diner(city="Mumbai")
    first = user.say("show me the menu of Masala Cafe 68", search(query="Masala Cafe 68"), [("get_menu", {"restaurant_id": "R068"})], "Which one?")
    assert "15 of 25" in first["text"]
    seen, last = all_pages(user, first)
    assert set(seen) == {key for key, dish in DISHES.items() if dish["restaurant_id"] == "R068"} and "all 25" in last["text"]


def test_more_after_alternatives_gives_other_alternatives(diner):  # noqa: F811
    user = diner(diet="veg", city="Bengaluru", budget=500)
    first = user.say("biryani", search(query="biryani"), "No.")
    assert first["dishes_are_alternatives"]
    more = user.say("show me more")
    assert more["dishes"] and more["dishes_are_alternatives"] and not {*ids(more)} & {*ids(first)}
    assert not any("Biryani" in one["restaurant"]["name"] for one in more["dishes"])


def test_a_waiting_order_is_not_confirmed_by_looking_on(diner):  # noqa: F811
    user = diner(city="Mumbai")
    user.say("show me biryani", search(query="biryani"), "Which one?")
    user.say("the second one", PREVIEW, "Hm.")
    assert user.cart()["items"]
    more = user.say("show me more options")
    assert more["dishes"] and more["awaiting"] is None
    assert user.say("yes", "Which one?")["order"] is None and user.orders() == []


@pytest.mark.parametrize(
    "message",
    ["show me more", "Show more please", "more", "more options", "any other options?", "anything else?", "what else do you have?", "next",
     "show me more biryani", "more biryanis please", "show the next ones", "aur dikhao"],
)  # fmt: skip
def test_ways_to_ask_for_more(diner, down, message):  # noqa: F811
    user = diner(city="Mumbai")
    first = user.say("show me biryani", search(query="biryani"), "Which one?")
    down()
    more = user.say(message)
    assert more["dishes"] and not {*ids(more)} & {*ids(first)}


@pytest.mark.parametrize(
    "message",
    ["something else", "one more", "add one more", "show me more spicy ones", "more dosas under 200", "tell me more", "more, but no dairy",
     "I am allergic to nuts, show me more", "no more than 300", "show me more biryani and a dosa"],
)  # fmt: skip
def test_other_wishes_are_left_to_genie(message):
    assert (found := order_command(message)) is None or found.what


def test_more_of_another_dish_is_a_new_search(diner):  # noqa: F811
    user = diner(city="Mumbai")
    user.say("show me biryani", search(query="biryani"), "Which one?")
    reply = user.say("show me more dosas", search(query="dosa"), "Which one?")
    assert reply["dishes"] and all("Dosa" in one["dish"]["name"] for one in reply["dishes"])


def test_without_a_list_the_model_answers(diner):  # noqa: F811
    assert diner().say("show me more", "More of what?")["text"] == "More of what?"


# The cheapest, the best rated and the fastest


FIGURES = {
    "cheapest": lambda dish: dish["price"], "fastest": eta_of, "best rated": lambda dish: -dish["rating"],
    "most expensive": lambda dish: -dish["price"], "spiciest": lambda dish: -dish["spice_level"],
}  # fmt: skip


@pytest.mark.parametrize("city", ["Mumbai", "Hyderabad", "Chennai"])
@pytest.mark.parametrize("which", FIGURES)
def test_a_superlative_is_of_all_that_fit(diner, down, city, which):  # noqa: F811
    user = diner(city=city)
    user.say("show me biryani", search(cuisine="Biryani"), "Which one?")
    down()
    reply = user.say(f"which is the {which}?")
    all_of_them = [DISHES[key] for key in expected({"city": city, "diet": "nonveg", "allergens": []}, {"query": "biryani"})]
    figure = FIGURES[which]
    assert len(reply["dishes"]) == 1 and figure(DISHES[ids(reply)[0]]) == min(map(figure, all_of_them))
    assert f"{which} of the {len(all_of_them)}" in reply["text"]
    # Nothing is chosen for the user.
    assert reply["awaiting"] is None and not user.cart()["items"]


@pytest.mark.parametrize(("message", "which"), [("the cheapest one", "cheapest"), ("the fastest one please", "fastest"), ("the best rated one", "best rated")])
def test_taking_the_best_takes_the_best_of_all(diner, message, which):  # noqa: F811
    user = diner(city="Hyderabad")
    user.say("show me biryani", search(cuisine="Biryani"), "Which one?")
    reply = user.say(message, "Which one?", "Which one?")
    all_of_them = [DISHES[key] for key in expected({"city": "Hyderabad", "diet": "nonveg", "allergens": []}, {"query": "biryani"})]
    chosen = DISHES[user.cart()["items"][0]["dish"]["id"]]
    assert FIGURES[which](chosen) == min(map(FIGURES[which], all_of_them))
    assert reply["awaiting"] == "confirmation" and user.orders() == []


def test_then_it_can_be_taken(diner):  # noqa: F811
    user = diner(city="Mumbai")
    user.say("show me biryani", search(cuisine="Biryani"), "Which one?")
    best = ids(user.say("which one is the fastest?"))[0]
    reply = user.say("I'll take it", "Which one?", "Which one?")
    assert user.cart()["items"][0]["dish"]["id"] == best and reply["awaiting"] == "confirmation"


def test_every_card_can_be_ordered(diner):  # noqa: F811
    user = diner(city="Hyderabad")
    first = user.say("show me biryani", search(query="biryani"), "Which one?")
    seen, _ = all_pages(user, first)
    assert len(seen) == 100  # of 125: one restaurant is closed
    assert all(RESTAURANTS[DISHES[key]["restaurant_id"]]["is_open"] for key in seen)
    assert re.search(r"100", first["text"]) and "125" not in json.dumps(first)


SORTED = [("the cheapest", "price", "cheapest"), ("the best rated", "rating", "best rated"), ("the fastest", "eta", "fastest")]


@pytest.mark.parametrize("arguments", [{"cuisine": "Biryani"}, {"query": "biryani"}])
@pytest.mark.parametrize(("words", "sort", "which"), SORTED)
def test_sorted_dishes_stay_sorted_over_the_pages(diner, arguments, words, sort, which):  # noqa: F811
    user = diner(city="Hyderabad")
    first = user.say(f"show me {words} biryani options", search(**arguments, sort=sort), "Which one?")
    second = user.say("show me more")
    all_of_them = [DISHES[key] for key in expected({"city": "Hyderabad", "diet": "nonveg", "allergens": []}, {"query": "biryani"})]
    figure = FIGURES[which]
    assert [figure(DISHES[key]) for key in ids(first) + ids(second)] == sorted(map(figure, all_of_them))[:12]


# "Compare these", and another name of a cuisine


@pytest.mark.parametrize("message", ["compare these", "Can you compare them please?", "compare these dishes"])
def test_a_comparison_covers_every_dish_on_the_screen(diner, down, message):  # noqa: F811
    user = diner(city="Delhi")
    first = user.say("show me paneer dishes", search(query="paneer"), "Which one?")
    down()
    reply = user.say(message)
    shown = [DISHES[key] for key in ids(first)]
    assert ids(reply) == ids(first)
    for label, figure in (("Cheapest", "price"), ("Best rated", "rating"), ("Fastest", "eta")):
        line = next(line for line in reply["text"].split("\n") if line.startswith(label))
        best = min(shown, key=lambda dish: {"price": dish["price"], "rating": -dish["rating"], "eta": eta_of(dish)}[figure])
        assert str({"price": best["price"], "rating": best["rating"], "eta": eta_of(best)}[figure]) in line
    assert reply["awaiting"] is None and not user.cart()["items"]


def test_a_named_comparison_is_left_to_genie():
    assert order_command("compare the dosa and the idli") is None


@pytest.mark.parametrize("arguments", [{"query": "indo chinese"}, {"cuisine": "Chinese", "query": "indo"}, {"cuisine": "Indo-Chinese"}])
def test_indo_chinese_is_chinese(diner, arguments):  # noqa: F811
    reply = diner(city="Pune").say("indo chinese food please", search(**arguments), "Which one?", "Which one?")
    assert reply["dishes"] and not reply["dishes_are_alternatives"]
    assert all(one["restaurant"]["cuisine"] == "Chinese" for one in reply["dishes"])


# Every city and every kind of dish

KINDS = sorted({dish["name"].split(" (")[0] for dish in DISHES.values()})


@pytest.mark.parametrize("city", ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"])
@pytest.mark.parametrize("part", range(4))
def test_the_chat_reaches_every_dish_of_every_kind(diner, down, record_property, city, part):  # noqa: F811
    profile = {"city": city, "diet": "nonveg", "allergens": []}
    for kind in KINDS[part::4]:
        user = diner(**profile)  # Each user may only send so many messages a minute.
        right = expected(profile, {"query": kind})
        first = user.say(f"show me {kind.lower()}", search(query=kind), "Which one?")
        if right:
            assert not first["dishes_are_alternatives"], (city, kind)
            seen, _ = all_pages(user, first)
            assert set(seen) == right and len(seen) == len(right), (city, kind)
        else:
            places = [RESTAURANTS[dish["restaurant_id"]] for dish in DISHES.values() if dish["name"].split(" (")[0] == kind]
            reason = "closed right now" if any(place["city"] == city for place in places) else "not available in"
            assert reason in first["text"] and first["dishes_are_alternatives"], (city, kind)
            seen = []
        record_property(f"{city} | {kind}", f"{len(right)} expected, {len(seen)} shown")
        user.web.close()
