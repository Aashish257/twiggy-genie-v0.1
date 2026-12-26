"""Ordinary sentences that once met an artificial limit or a wrong answer (final audit, 9.1.1)."""

import json
import re
from pathlib import Path

import httpx
import pytest
from test_agent import FIND, PREVIEW, add, base_url, diner, model  # noqa: F401
from test_order_words import down, ordered  # noqa: F401

from app.agent import changes
from app.agent.order_words import order_command
from app.services.catalog import search_words

pytestmark = pytest.mark.usefixtures("catalog")

DATA = Path(__file__).resolve().parent.parent / "data" / "twiggy_genie_v1"


# Other spellings of Indian dishes


@pytest.mark.parametrize(
    ("typed", "written"),
    [("biriyani", "biryani"), ("briyani", "biryani"), ("panner butter masala", "paneer butter masala"), ("panir", "paneer"),
     ("masala dosai", "masala dosa"), ("dhosa", "dosa"), ("idly", "idli"), ("medu wada", "medu vada"), ("chola bhatura", "chole bhature")],
)  # fmt: skip
def test_a_common_spelling_finds_the_dish(shopper, typed, written):
    user = shopper(city="Mumbai" if written == "biryani" else "Bengaluru")  # where each is sold
    found, same = (user.request("GET", f"/api/restaurants?query={words}")["items"] for words in (typed, written))
    assert found and found == same
    assert all(written.split()[-1] in dish["name"].lower() for item in found for dish in item["dishes"])


def test_no_name_of_the_dataset_is_rewritten():
    from app.services.catalog import SPELLINGS

    dishes = json.loads((DATA / "dishes.json").read_text())
    places = json.loads((DATA / "restaurants.json").read_text())
    text = " ".join([*(d["name"] for d in dishes), *(f"{p['name']} {p['cuisine']}" for p in places)]).lower()
    words = set(re.findall(r"[^\W_]+", text))
    assert not words & set(SPELLINGS)
    assert set(SPELLINGS.values()) <= words
    assert search_words("Biriyanis") == ["biryani"]


# Questions about the cart, the orders and the profile


@pytest.mark.parametrize("message", ["What's in my cart?", "show my cart", "Show me the cart please", "view cart", "what is in the basket", "my cart"])
def test_the_cart_can_be_asked_for(message):
    assert order_command(message).action == "cart"


@pytest.mark.parametrize("message", ["show my orders", "Show me my past orders", "my order history", "what did I order last time?", "previous orders please"])
def test_past_orders_can_be_asked_for(message):
    assert order_command(message).action == "history"


@pytest.mark.parametrize(
    "message",
    ["are there peanuts in my cart?", "what's in my cart, I am allergic to nuts", "show my cart and order it", "empty my cart",
     "order my last order again", "repeat my last order", "show my order", "add it to my cart", "what's in my cart that has milk?",
     "change my address and add a dosa", "change my city to Mumbai, no peanuts", "change my budget to 500", "change my diet to vegan",
     "change my address to the nut allergy ward", "what's the city's best dosa"],
)  # fmt: skip
def test_more_than_the_question_is_left_to_genie(message):
    assert order_command(message) is None


def test_the_cart_is_shown_without_the_model(diner, down):  # noqa: F811
    user = diner()
    empty = user.say("what's in my cart?")
    down()
    reply = user.say("what's in my cart?")
    for one in (empty, reply):
        assert "cart is empty" in one["text"] and "restaurants here list" not in one["text"]
    user.web.post("/api/cart/items", json={"dish_id": "D0001"}).raise_for_status()
    reply = user.say("show my cart")
    assert "1 × Mysore Masala Dosa: ₹343" in reply["text"] and "Total: ₹343" in reply["text"]
    assert reply["error"] is None and reply["model_use"]["calls"] == 0


def test_looking_at_the_cart_is_no_step_towards_an_order(diner):  # noqa: F811
    user = diner()
    user.say("dosa", FIND, add(), PREVIEW)
    # A question that is still open stays open, for the same order.
    assert user.say("show my cart")["awaiting"] == "confirmation"
    user.say("no thanks, not now")
    reply = user.say("show me my cart")
    assert reply["awaiting"] is None and reply["preview"] is None
    assert user.say("yes", "What would you like?")["order"] is None and user.orders() == []
    # The way on that the answer names does work, with a new question.
    assert 'say "show my order"' in reply["text"]
    assert user.say("show my order", PREVIEW)["awaiting"] == "confirmation" and user.orders() == []
    assert user.say("yes")["order"]["total"] == 343


def test_showing_the_cart_does_not_pass_an_open_allergy(diner):  # noqa: F811
    user = diner()
    user.web.post("/api/cart/items", json={"dish_id": "D0001"}).raise_for_status()
    user.say("my friend is allergic to sesame", "Okay.")
    reply = user.say("what's in my cart?")
    assert reply["awaiting"] is None and "sesame" in reply["text"]
    assert user.say("yes")["order"] is None and user.orders() == []


def test_past_orders_have_a_true_answer(diner, down):  # noqa: F811
    user = diner()
    down()
    assert "no order yet" in user.say("show my past orders")["text"]
    order = ordered_directly(user)
    reply = user.say("show my past orders")
    assert "Orders page" in reply["text"] and reply["model_use"]["calls"] == 0
    # What was eaten before stays out of the chat, and so away from the model.
    assert order["order_id"] not in reply["text"] and "Dosa" not in reply["text"]


def ordered_directly(user):
    user.web.post("/api/cart/items", json={"dish_id": "D0001"}).raise_for_status()
    shown = user.web.post("/api/orders/preview", json={}).json()
    return user.web.post("/api/orders", json={"confirmation_id": shown["confirmation_id"], "approvals": []}).json()


@pytest.mark.parametrize(
    "message", ["what's my delivery address?", "change my address", "change my city to Mumbai", "Update my address to 12 MG Road", "what is my city?"]
)
def test_the_address_and_city_are_on_the_profile_page(diner, down, message):  # noqa: F811
    user = diner()
    down()
    reply = user.say(message)
    assert "Profile page" in reply["text"] and "Bengaluru" in reply["text"]
    assert reply["error"] is None and "MG Road" not in reply["text"]


def test_the_budget_is_known(diner, down):  # noqa: F811
    down()
    assert "₹450" in diner(budget=450).say("what's my budget?")["text"]
    assert "no usual budget" in diner().say("what is my budget?")["text"]


def test_another_city_in_the_message_is_not_ignored(diner):  # noqa: F811
    user = diner()
    reply = user.say("I am in Mumbai today, show me masala dosa", [("search_restaurants", {"query": "masala dosa"})], "Here are some.")
    assert "Mumbai" in reply["text"] and "Bengaluru" in reply["text"] and "Profile page" in reply["text"]
    assert reply["dishes"]
    same = user.say("I am in Bangalore, show me masala dosa", [("search_restaurants", {"query": "masala dosa"})], "Here are some.")
    assert "Profile page" not in same["text"]


# Small changes to the only dish


@pytest.mark.parametrize(
    ("message", "more"),
    [("add one more", 1), ("one more please", 1), ("another one", 1), ("add 2 more", 2), ("add two more plates", 2),
     ("one more dosa and a lassi", None), ("one more thing", None), ("show me one more", None), ("add more", None)],
)  # fmt: skip
def test_how_many_more(message, more):
    assert changes.more_of_it(message) == more


def test_one_more_and_remove_it_act_on_the_only_dish(diner):  # noqa: F811
    user = diner()
    user.web.post("/api/cart/items", json={"dish_id": "D0001"}).raise_for_status()
    reply = user.say("add one more", "Sure, what would you like to add?")
    assert user.cart()["items"][0]["quantity"] == 2 and reply["awaiting"] == "confirmation" and user.orders() == []
    reply = user.say("remove it", "Which one?")
    assert user.cart()["items"] == [] and "cart is empty" in reply["text"]


def test_with_two_dishes_genie_still_has_to_ask(diner):  # noqa: F811
    user = diner()
    menu = user.web.get("/api/restaurants/R001/menu").json()["dishes"]
    for dish in [one for one in menu if one["price"] < 600][:2]:
        user.web.post("/api/cart/items", json={"dish_id": dish["id"]}).raise_for_status()
    before = user.cart()["items"]
    user.say("remove it", "Which one?")
    user.say("add one more", "Of which?")
    assert [(i["dish"]["id"], i["quantity"]) for i in user.cart()["items"]] == [(i["dish"]["id"], i["quantity"]) for i in before]


# An empty cart that still has rules


def test_an_empty_cart_with_rules_says_how_to_start_again(diner):  # noqa: F811
    user = diner()
    user.say("my friend is allergic to sesame", "Okay.")
    assert user.cart()["limits"]["unverified"] == ["sesame"]
    reply = user.say("empty my cart", "Your cart is already empty.")
    assert "sesame" in reply["text"] and "Start a new order" in reply["text"]
    # A chat message can't lift the rule. The button in the cart does.
    assert user.cart()["limits"]["unverified"] == ["sesame"]
    user.web.delete("/api/cart").raise_for_status()
    assert not user.cart()["limits"].get("unverified")
    user.web.post("/api/cart/items", json={"dish_id": "D0001"}).raise_for_status()
    assert "sesame" not in user.say("show my cart")["text"]


def test_emptying_the_cart_in_the_app_ends_the_limit_of_the_order(diner):  # noqa: F811
    user = diner()
    user.say("dosa, my total limit is 500 rupees", FIND, add(), PREVIEW)
    assert user.cart()["limits"]["max_total"] == 500
    user.say("two dosas please", FIND, add(quantity=2), PREVIEW)
    assert user.cart()["total"] <= 500  # The limit holds as long as the order does.
    user.web.delete("/api/cart").raise_for_status()
    user.say("two dosas please", FIND, add(quantity=2), PREVIEW)
    assert user.cart()["total"] == 686
    # The same limit, said again, counts again.
    user.web.delete("/api/cart").raise_for_status()
    user.say("dosa, my total limit is 500 rupees", FIND, add(), PREVIEW)
    assert user.cart()["limits"]["max_total"] == 500
    user.web.delete("/api/cart").raise_for_status()
    user.say("two dosas, my total limit is 500 rupees", FIND, add(quantity=2), PREVIEW)
    assert user.cart()["total"] <= 500


def test_the_account_never_reaches_the_model(base_url, model):  # noqa: F811
    email, password, address = "someone.private@example.com", "Secret-pw-991", "77 Hidden Lane"
    profile = {"diet": "nonveg", "city": "Bengaluru", "allergens": [], "address": address}
    web = httpx.Client(base_url=base_url, timeout=30)
    signed_up = web.post("/api/auth/signup", json={"email": email, "password": password, "profile": profile})
    web.headers["Authorization"] = f"Bearer {signed_up.json()['token']}"
    for message, steps in (
        ("dosa", [FIND, add(), PREVIEW]),
        ("something nicer please", ["Like what?"]),
        ("which one is popular", ["This one."]),
    ):
        model.steps = list(steps)
        text = web.post("/api/chat", json={"message": message}).json()["text"]
        assert address in text or message != "dosa"  # The user does see where it goes.
    asked = repr([messages for messages, _ in model.prompts])
    assert "Mysore Masala Dosa" in asked
    for private in (email, "someone.private", password, address, "Hidden Lane"):
        assert private not in asked


def test_every_check_of_a_message_reads_the_same_spelling(diner):  # noqa: F811
    user = diner()
    # The allergens come from the catalog, not from the model.
    reply = user.say("are there nuts in the medu wada?", "No, it is fine.")
    assert reply["text"].startswith("Medu Vada") and "only what the restaurants list" in reply["text"]
    user.say("Panner dishes please", "Which one?")
    assert user.model.read[-1] == "paneer dishes please"  # The food check
    assert user.model.prompts[-1][0][-1].content.startswith("paneer dishes please")
    shown = user.web.get("/api/chat").json()
    assert "Panner dishes please" in json.dumps(shown)  # On the screen it stays as typed.


def test_an_allergy_with_another_spelling_is_an_allergy(diner):  # noqa: F811
    user = diner()
    user.say("I am allergic to panner", "Okay.")
    assert user.cart()["limits"]["allergens"] == ["dairy"]
