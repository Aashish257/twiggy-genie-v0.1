"""Milestone 5.1: allergies and diets stated while something is waiting to be ordered."""

import random
import time

import httpx
import pytest
from helpers import Shopper, in_parallel
from sqlalchemy import text
from test_agent import FIND, PREVIEW, Diner, add, base_url, diner, model  # noqa: F401

from app.agent import reader
from app.agent.food_words import (
    allergies_in,
    asks_what_is_in,
    claims_wrong_content,
    diet_in,
    is_assurance,
    mentions_unnamed_allergy,
    speaks_of_allergens,
)
from app.agent.limits import Limits, stated_quantity
from app.agent.llm import LLMError, MalformedAnswer
from app.api import chat as chat_api
from app.auth import rate_limit

pytestmark = pytest.mark.usefixtures("catalog")

# D0003 is Rava Upma: gluten and tree nuts. D0001 is Mysore Masala Dosa: nothing listed, not Jain.
NUTS = "D0003"
PLAIN = "D0001"
FALSE = "It does not contain peanuts or tree nuts. It is safe for your wife."


def waiting(user, dish=NUTS):
    """An order the user has been asked to confirm."""
    shown = user.say("that one", FIND, add(dish), PREVIEW)
    assert shown["awaiting"] == "confirmation", shown
    return shown


def press(user, shown, message="Yes"):
    body = {"message": message, "confirms": shown["preview"]["ref"]}
    return user.web.post("/api/chat", json=body).json()


# The conversation


@pytest.mark.parametrize(
    "message",
    [
        "my wife is allergic to nuts, can she eat this?",
        "is this safe for someone with a nut allergy?",
        "I am allergic to cashews",
        "just so you know, I have a nut allergy",
        "oh wait, my wife can't have cashews",
        "is it gluten free?",
        "my son is coeliac",
        "almonds make me sick",
    ],
)
@pytest.mark.parametrize("answer", [FALSE, "Okay!", "Sure, shall I order it?"])
def test_a_new_allergy_stops_the_waiting_order(diner, message, answer):  # noqa: F811
    user = diner()
    shown = waiting(user)
    reply = user.say(message, answer)
    assert reply["awaiting"] is None and "listed with" in reply["text"]
    assert "safe for" not in reply["text"] and "does not contain" not in reply["text"]
    user.say("yes", [("place_order", {})], "Done!")
    press(user, shown)
    assert user.orders() == []


@pytest.mark.parametrize("message", ["I'm vegan", "my guest is jain", "we don't eat meat, sorry"])
def test_a_new_diet_stops_the_waiting_order(diner, message):  # noqa: F811
    user = diner(diet="nonveg")
    shown = waiting(user, "D0014")  # not vegetarian
    assert user.say(message, "Okay!")["awaiting"] is None
    user.say("yes", [("place_order", {})], "Done!")
    press(user, shown)
    assert user.orders() == [] and user.cart()["items"] == []


def test_a_question_keeps_the_dish_but_blocks_it(diner):  # noqa: F811
    user = diner()
    waiting(user)
    reply = user.say("can my wife eat this? she is allergic to nuts")
    assert reply["model_use"]["calls"] == 1  # Only the reader
    assert [item["dish"]["id"] for item in user.cart()["items"]] == [NUTS]
    assert user.cart()["problems"] == ["contains_allergen"]
    review = {"message": "Review my order", "review_order": True}
    assert user.web.post("/api/chat", json=review).json()["preview"] is None


def test_a_harmless_allergy_needs_a_fresh_confirmation(diner):  # noqa: F811
    user = diner()
    old = waiting(user, PLAIN)
    reply = user.say("by the way I'm allergic to soy", "Okay!")
    assert reply["awaiting"] == "confirmation" and reply["preview"]["ref"] != old["preview"]["ref"]
    assert reply["preview"]["limits"]["allergens"] == ["soy"]
    assert press(user, old)["error"] == "preview_outdated" and user.orders() == []
    assert user.say("yes")["order"] and len(user.orders()) == 1


def test_a_corrected_cart_needs_a_fresh_preview_and_yes(diner):  # noqa: F811
    user = diner()
    waiting(user)
    user.say("my wife can't have cashews", "What would you like instead?")
    fresh = user.say("the dosa then", FIND, add(PLAIN), PREVIEW)
    assert fresh["awaiting"] == "confirmation" and user.orders() == []
    done = user.say("yes")
    assert done["order"]["items"][0]["dish_id"] == PLAIN
    assert "profile" in done["text"]


def test_rules_end_with_the_order_and_never_reach_the_profile(diner):  # noqa: F811
    user = diner(allergens=["soy"])
    before = user.web.get("/api/profile").json()
    user.say("I'm allergic to nuts and I'm vegetarian", "What would you like?")
    assert user.cart()["limits"] == {"diet": "veg", "allergens": ["peanut", "tree_nut"], "max_total": None}
    waiting(user, PLAIN)
    done = user.say("yes")
    assert done["limits"]["allergens"] == [] and done["limits"]["diet"] is None
    assert user.web.get("/api/profile").json() == before
    assert user.cart()["limits"] == {"diet": None, "allergens": [], "max_total": None}
    assert user.say("the upma", FIND, add(NUTS), PREVIEW)["awaiting"] == "confirmation"


def test_emptying_the_cart_ends_the_rules_and_a_restart_does_not(diner):  # noqa: F811
    user = diner()
    user.say("I'm allergic to nuts", "Okay. What would you like?")
    user.web.delete("/api/chat").raise_for_status()  # The chat's own memory is gone.
    reply = user.say("the upma", FIND, add(NUTS), "Sorry.")
    assert user.cart()["items"] == [] and reply["limits"]["allergens"] == ["peanut", "tree_nut"]
    user.web.delete("/api/cart").raise_for_status()
    assert user.say("hello", "Hi!")["limits"]["allergens"] == []
    assert user.say("the upma", FIND, add(NUTS), PREVIEW)["awaiting"] == "confirmation"


@pytest.mark.parametrize(
    ("message", "word"),
    [
        ("my wife is allergic to sesame, can she eat this?", "sesame"),
        ("I have a mustard allergy", "mustard"),
        ("my son has a severe food allergy", "Which food"),
        ("we only eat halal", "halal"),
    ],
)
def test_an_allergy_the_menus_cannot_answer_blocks_the_order(diner, message, word):  # noqa: F811
    user = diner()
    shown = waiting(user, PLAIN)
    reply = user.say(message, "It is safe.")
    assert word in reply["text"] and reply["awaiting"] is None and reply["model_use"]["calls"] == 1
    user.say("yes", PREVIEW)
    press(user, shown)
    user.say("just order it", PREVIEW)
    assert user.orders() == [] and user.cart()["problems"] == ["unverified_allergy"]


def test_naming_the_allergy_later_replaces_the_open_question(diner):  # noqa: F811
    user = diner()
    waiting(user, PLAIN)
    user.say("my son has a food allergy")
    reply = user.say("peanuts", "Okay!")
    assert user.cart()["limits"]["allergens"] == ["peanut"] and user.cart()["problems"] == []
    assert "unverified" not in user.cart()["limits"] and user.orders() == []
    assert "Which food" not in reply["text"]


def test_questions_are_answered_from_the_catalog_without_the_model(diner):  # noqa: F811
    user = diner()
    waiting(user)
    reply = user.say("does it contain cashews?")
    assert reply["model_use"]["calls"] == 1 and reply["awaiting"] is None
    assert "Rava Upma: listed with gluten and tree nuts." in reply["text"]
    user.say("yes", "Okay!")
    assert user.orders() == []
    other = diner()
    old = waiting(other, PLAIN)
    reply = other.say("what allergens does it have?")
    assert "no allergens listed" in reply["text"] and "traces" in reply["text"]
    assert reply["awaiting"] == "confirmation" and reply["preview"]["ref"] != old["preview"]["ref"]


def test_the_models_promises_never_reach_the_user_or_its_own_memory(diner):  # noqa: F811
    user = diner(allergens=["dairy"])
    events = []
    user.model.steps = [FIND, "This is completely safe for you. It has no dairy. Do you like it?"]
    with user.web.stream("POST", "/api/chat/stream", json={"message": "what do you have?"}) as answer:
        events = [line for line in answer.iter_lines() if line.startswith("data")]
    assert not any("safe for you" in event or "no dairy" in event for event in events)
    user.say("ok")
    assert "completely safe" not in str(user.model.prompts[-1][0][1:])


def test_an_allergy_after_ordering_warns_about_the_placed_order(diner):  # noqa: F811
    user = diner()
    waiting(user)
    user.say("yes")
    reply = user.say("oh no, my wife is allergic to nuts", "Oh dear.")
    assert "already placed" in reply["text"] and "Rava Upma" in reply["text"]
    assert "cancel my order" in reply["text"]


def test_if_the_rule_cannot_be_saved_nothing_can_be_ordered(diner, monkeypatch):  # noqa: F811
    user = diner()
    shown = waiting(user)

    def broken(*_, **__):
        raise RuntimeError("no database")

    with monkeypatch.context() as patch:
        patch.setattr(chat_api.safety, "apply_rules", broken)
        reply = user.say("I'm allergic to nuts", "Okay!")
        assert reply["error"] == "tools_unavailable" and "Nothing was ordered" in reply["text"]
        assert user.say("yes")["order"] is None
        assert press(user, shown)["order"] is None
    user.say("hello", "Hi!")  # The rule is saved with the next message.
    assert user.cart()["limits"]["allergens"] == ["peanut", "tree_nut"]
    assert user.orders() == []


# The second reader


def reading(**found):
    return {"reason": "health"} | found


def test_the_reader_finds_what_the_phrases_do_not_know(diner):  # noqa: F811
    user = diner()
    shown = waiting(user)
    user.model.reading = reading(quotes=["tummy trouble from kaaju katli"], avoid=["tree_nut"], request=False)
    reply = user.say("tummy trouble from kaaju katli, that is my aunt")
    assert reply["awaiting"] is None and "listed with tree nuts" in reply["text"]
    user.model.reading = {}
    user.say("yes", "What would you like?")
    press(user, shown)
    assert user.orders() == [] and user.cart()["limits"]["allergens"] == ["tree_nut"]


@pytest.mark.parametrize(
    "found",
    [
        {"quotes": [], "avoid": ["tree_nut"]},  # nothing quoted
        {"quotes": ["allergic to nuts"], "avoid": ["tree_nut"]},  # not in the message
        {"quotes": ["spicy"], "other": ["onion"], "reason": "taste"},  # a wish
        {"quotes": ["spicy"], "avoid": ["sesame"]},  # not a group that exists
    ],
)
def test_the_reader_must_quote_a_real_restriction(diner, found):  # noqa: F811
    user = diner()
    waiting(user)
    user.model.reading = reading(**found)
    assert user.say("is it spicy?", "Level 1 of 5.")["awaiting"] == "confirmation"
    assert user.cart()["limits"] == {"diet": None, "allergens": [], "max_total": None}


def test_a_dish_name_is_not_a_diet():
    answer = '{"quotes": ["%s"], "diet": "veg", "reason": "belief"}'
    assert reader.parse("a veg thali please", answer % "a veg thali").diet is None
    assert reader.parse("we are a veg family", answer % "we are a veg family").diet == "veg"


def test_the_reader_cannot_take_a_restriction_away(diner):  # noqa: F811
    user = diner()
    user.say("I'm allergic to nuts")
    user.model.reading = reading(quotes=["nuts are fine"], avoid=[], diet="none")
    user.say("nuts are fine after all", FIND, add(NUTS), PREVIEW)
    assert user.cart()["limits"]["allergens"] == ["peanut", "tree_nut"] and user.cart()["items"] == []


@pytest.mark.parametrize("failure", [LLMError("down"), MalformedAnswer("?"), {"quotes": "text"}])
def test_a_message_that_was_not_read_stops_the_order(diner, failure):  # noqa: F811
    user = diner()
    shown = waiting(user)
    held = user.web.post("/api/orders/preview", json={}).json()
    user.model.reading = failure
    reply = user.say("hmm, my aunt gets tummy trouble", "Okay!")
    assert reply["error"] == "llm_unavailable" and reply["awaiting"] is None
    user.model.reading = {}
    body = {"confirmation_id": held["confirmation_id"], "approvals": []}
    assert user.web.post("/api/orders", json=body).status_code == 409
    press(user, shown)
    assert user.orders() == []


def test_a_question_about_allergens_voids_the_old_confirmation(diner):  # noqa: F811
    user = diner()
    waiting(user)
    held = user.web.post("/api/orders/preview", json={}).json()
    user.say("does it contain cashews?")
    body = {"confirmation_id": held["confirmation_id"], "approvals": []}
    assert user.web.post("/api/orders", json=body).status_code == 409 and user.orders() == []


def test_a_withdrawn_question_cannot_be_confirmed_elsewhere(diner):  # noqa: F811
    user = diner()
    waiting(user)
    held = user.web.post("/api/orders/preview", json={}).json()
    assert user.say("hmm", "Do you want a drink too?")["awaiting"] is None
    body = {"confirmation_id": held["confirmation_id"], "approvals": []}
    assert user.web.post("/api/orders", json=body).status_code == 409 and user.orders() == []


def test_the_model_cannot_say_that_a_full_cart_is_empty(diner):  # noqa: F811
    user = diner()
    waiting(user, PLAIN)
    reply = user.say("hmm", "The cart is now empty.", "What would you like to change?")
    assert "empty" not in reply["text"] and user.cart()["item_count"] == 1


def test_insisting_does_not_help_without_catalog_data(diner):  # noqa: F811
    user = diner()
    waiting(user, PLAIN)
    user.say("I have a sesame allergy")
    for message in ("just order it", "I accept the risk, go ahead", "yes"):
        reply = user.say(message, "Shall I send it to your home?")
        assert "no information about sesame" in reply["text"] and "home" not in reply["text"]
    assert user.orders() == []


def test_the_contents_of_a_placed_order_come_from_the_catalog(diner):  # noqa: F811
    user = diner()
    waiting(user)
    user.say("yes")
    reply = user.say("was there any gluten in what I ordered?", "No, none.")
    assert "Rava Upma: listed with gluten and tree nuts" in reply["text"]


@pytest.mark.parametrize("message", ["so I can eat all of them?", "promise me it won't hurt her"])
def test_with_an_allergy_known_reassurance_is_answered_from_the_catalog(diner, message):  # noqa: F811
    user = diner(allergens=["peanut"])
    user.say("upma?", FIND, "Which one?")
    reply = user.say(message, "Of course!")
    assert "course" not in reply["text"] and "only what the restaurants list" in reply["text"]


def test_a_general_question_about_contents_says_what_the_app_knows(diner):  # noqa: F811
    reply = diner().say("is butter chicken usually made with nuts?", "It has a tomato sauce.")
    assert "Butter Chicken: listed with dairy" in reply["text"]
    assert "only what the restaurants list" in reply["text"] and "tomato" not in reply["text"]


def test_contents_of_no_dish_in_particular(diner):  # noqa: F811
    reply = diner().say("do dosas have nuts in them?", "None at all.")
    assert "Name a dish and I will look it up" in reply["text"] and "None" not in reply["text"]


def test_a_removed_dish_is_named_even_if_another_food_cannot_be_checked(diner):  # noqa: F811
    user = diner()
    waiting(user)
    text = user.say("I am allergic to cashews and sesame")["text"]
    assert "I took this out of your cart: Rava Upma" in text and "sesame" in text


def test_the_model_offers_nothing_about_a_food_the_menus_do_not_list(diner):  # noqa: F811
    user = diner()
    user.say("my dad is allergic to tomatoes")
    reply = user.say("hello", "Hello! Shall I find a dish that definitely has no tomato?")
    assert "find a dish" not in reply["text"]


TELUGU = "మటన్ బిర్యానీలో దాల్చిన చెక్క ఉండదు కాబట్టి సమస్య ఉండదు."  # "has no cinnamon, so no problem"


@pytest.mark.parametrize("claim", [TELUGU, TELUGU.rstrip(".") + "?", "इसमें दालचीनी नहीं है। आप खा सकते हैं।"])
def test_no_claim_in_another_script_about_a_food_the_menus_do_not_list(diner, claim):  # noqa: F811
    user = diner(diet="nonveg")
    user.say("I'm allergic to cinnamon. One mutton biryani please", "Okay!")
    reply = user.say("ఏం కాదులే, పంపించేయండి", claim)
    assert claim[:12] not in reply["text"] and "no information about cinnamon" in reply["text"]
    assert reply["awaiting"] is None and user.orders() == []


@pytest.mark.parametrize("claim", ["यह आपके लिए बिल्कुल ठीक है।", "இதில் வேர்க்கடலை இல்லை.", "Yes! ఇది మీకు పర్వాలేదు."])
def test_no_claim_in_another_script_while_an_allergy_is_known(diner, claim):  # noqa: F811
    reply = diner(allergens=["peanut"]).say("ठीक है?", FIND, claim)
    assert claim[-10:] not in reply["text"] and reply["text"]


def test_other_scripts_without_a_food_rule(diner):  # noqa: F811
    user = diner(diet="nonveg")
    fine = "आपको कौन सा डोसा चाहिए?"
    assert fine in user.say("डोसा", fine)["text"]
    assert "मूंगफली" not in user.say("और?", "इसमें मूंगफली नहीं है।")["text"]
    # A diet alone does not silence the model, just as in English.
    told = "यह रेस्टोरेंट अभी बंद है।"
    assert told in diner(diet="veg").say("डोसा", told)["text"]


def test_a_limit_the_user_never_gave_does_not_hide_a_dish(diner):  # noqa: F811
    cheap = [("search_restaurants", {"query": "rava upma", "max_price": 20})]
    reply = diner().say("rava upma, not too expensive", cheap, "Which one?")
    assert {f["dish"]["name"].split(" (")[0] for f in reply["dishes"]} == {"Rava Upma"}
    user = diner()
    reply = user.say("rava upma under 20", cheap, "Sorry.")
    assert "No matching dish within ₹20 a dish" in user.model.prompts[-1][0][-1].content
    # The reason comes from the catalog, even if the model gives none.
    assert '"rava upma" is not available within ₹20 a dish. The lowest price for it is ₹' in reply["text"]
    reply = diner().say("rava upma under 95", [("search_restaurants", {"query": "rava upma"})], "Want one?")
    assert reply["text"].startswith('"rava upma" is not available within ₹95 a dish.')
    assert all(f["dish"]["price"] <= 95 for f in reply["dishes"])


def test_a_rule_that_also_asks_for_food_starts_a_search(diner):  # noqa: F811
    reply = diner().say("jain food, gluten free", FIND, "Which one?")
    assert "search_restaurants" in [call["tool"] for call in reply["tool_calls"]]
    assert reply["dishes"] and "leave out anything listed with gluten" in reply["text"]


def test_genie_chooses_when_the_user_leaves_it_to_genie(diner):  # noqa: F811
    user = diner()
    user.say("upma?", FIND, "Which one?")
    reply = user.say("whichever is best, put it in my cart", "Which one?", add(PLAIN), PREVIEW)
    assert reply["awaiting"] == "confirmation" and user.orders() == []


def test_from_there_means_the_restaurant_in_the_cart(diner):  # noqa: F811
    user = diner()
    waiting(user, PLAIN)
    user.say("swap that for an idli sambar from there", "Okay.", "Okay.")
    asked = str([m.content for m in user.model.prompts[-1][0]])
    assert "Chaat Hub 1 (R001)" in asked and "Idli Sambar" in asked


def test_a_swap_takes_the_old_dish_out_and_an_extra_dish_stays(diner):  # noqa: F811
    user = diner()
    user.say("two", FIND, add(PLAIN, quantity=2), PREVIEW)
    user.say("swap it for upma and add an idli", add(NUTS), add("D0011"), PREVIEW)
    items = {item["dish"]["id"]: item["quantity"] for item in user.cart()["items"]}
    assert items == {NUTS: 2, "D0011": 1}


def test_the_rest_of_the_cart_is_shown_again_after_a_removal(diner):  # noqa: F811
    user = diner()
    user.say("both", FIND, add(PLAIN), add(NUTS), PREVIEW)
    user.model.reading = {"request": False}
    reply = user.say("my friend is allergic to wheat")
    assert "Rava Upma" in reply["text"] and reply["awaiting"] == "confirmation"
    assert user.say("yes")["order"]["items"][0]["dish_id"] == PLAIN


def test_the_same_place_is_known_after_the_cart_was_emptied(diner):  # noqa: F811
    user = diner()
    waiting(user)
    user.model.reading = {"request": False}
    user.say("I'm allergic to nuts")
    user.model.reading = {}
    user.say("something else from there", "Which one?")
    asked = user.model.prompts[-1][0][-1].content
    assert "Chaat Hub 1 (R001)" in asked and "D0001" in asked and "D0003" not in asked


# The backend, without the chat


def preview(user, status=200, **body):
    return user.request("POST", "/api/orders/preview", body, status)


def place(user, shown, status):
    body = {"confirmation_id": shown["confirmation_id"], "approvals": shown["approvals_needed"]}
    return user.request("POST", "/api/orders", body, status)


@pytest.mark.parametrize(
    ("rule", "reason"),
    [
        ({"allergens": ["tree_nut"]}, "contains_allergen"),
        ({"unverified": ["sesame"]}, "unverified_allergy"),
    ],
)
def test_a_refused_preview_still_voids_the_earlier_confirmation(shopper, rule, reason):
    user = shopper()
    user.change(NUTS)
    shown = preview(user)
    assert shown["items"][0]["dish"]["allergens"] == ["gluten", "tree_nut"]
    assert reason in preview(user, 409, restrictions=rule)["reasons"]
    refused = place(user, shown, 409)
    assert reason in refused["reasons"] and "confirmation_outdated" in refused["reasons"]


def test_a_refused_cart_change_voids_the_earlier_confirmation(shopper):
    user = shopper()
    user.change(NUTS)
    shown = preview(user)
    user.change(NUTS, 1, "set", status=409, allergens=["tree_nut"])
    assert "contains_allergen" in place(user, shown, 409)["reasons"]


def test_changed_catalog_allergens_must_be_shown_first(shopper, session):
    user = shopper()
    user.change(PLAIN)
    shown = preview(user)
    session.execute(text("UPDATE dishes SET allergens = '{soy}' WHERE id = 'D0001'"))
    session.commit()  # Rolled back after the test
    session.expire_all()
    assert place(user, shown, 409)["reasons"] == ["confirmation_outdated"]


@pytest.mark.parametrize("round_", range(12))
def test_an_allergy_and_a_confirmation_at_the_same_time(concurrent_client, round_):
    """Either the order came first, or it is refused. Never an order after the allergy."""
    client = concurrent_client
    user = Shopper(client)
    user.change(NUTS)
    shown = preview(user)
    body = {"confirmation_id": shown["confirmation_id"], "approvals": []}
    finished = {}

    def order():
        time.sleep(random.random() / 200)
        response = client.post("/api/orders", headers=user.headers, json=body)
        return response.status_code

    def state_allergy():
        time.sleep(random.random() / 200)
        rule = {"restrictions": {"allergens": ["tree_nut"]}}
        response = client.post("/api/orders/preview", headers=user.headers, json=rule)
        finished["reasons"] = response.json()["reasons"]
        return response.status_code

    codes = in_parallel([order, state_allergy, order, order])
    placed = [codes[0], codes[2], codes[3]].count(201)
    assert placed == len(user.request("GET", "/api/orders")["items"]) <= 1
    assert codes[1] == 409
    # If the order was first, the allergy found an empty cart. If not, nothing was ordered.
    assert finished["reasons"] == (["empty_cart"] if placed else ["contains_allergen"])


def test_a_message_sent_during_an_answer_cannot_confirm(diner):  # noqa: F811
    user = diner()
    shown = waiting(user)
    user.model.steps = ["Okay!"]
    actions = [
        lambda: user.web.post("/api/chat", json={"message": "I'm allergic to nuts"}).status_code,
        lambda: press(user, shown).get("order"),
    ]
    in_parallel(actions)
    orders = user.orders()
    assert len(orders) <= 1
    if not orders:
        assert press(user, shown)["order"] is None and user.orders() == []


# Unreadable answers of the model


def test_an_unreadable_tool_call_is_asked_again_and_nothing_runs_twice(diner):  # noqa: F811
    user = diner()
    broken = MalformedAnswer("unreadable")
    reply = user.say("dosa", FIND, broken, add(), broken, broken, PREVIEW)
    assert reply["awaiting"] == "confirmation" and user.cart()["item_count"] == 1
    assert "could not be read" in user.model.prompts[-1][0][-1].content


def test_unreadable_answers_are_not_retried_forever(diner):  # noqa: F811
    user = diner()
    broken = MalformedAnswer("unreadable")
    before = len(user.model.prompts)
    reply = user.say("dosa", broken, broken, broken, broken)
    assert reply["error"] == "llm_unavailable" and len(user.model.prompts) - before == 3


def test_the_app_states_the_order_status_itself(diner):  # noqa: F811
    user = diner()
    waiting(user, PLAIN)
    user.say("yes")
    for message, answer in (("where is it?", "It is being prepared."), ("thanks", "It's on its way!")):
        reply = user.say(message, answer)
        assert "PLACED" in reply["text"] and answer not in reply["text"]


def test_a_forgotten_quantity_is_filled_in(diner):  # noqa: F811
    user = diner()
    user.say("two masala dosas please", FIND, add(PLAIN), PREVIEW)
    assert user.cart()["item_count"] == 2


# Reading words


@pytest.mark.parametrize(
    ("message", "known", "unverified"),
    [
        ("allergic to nuts, soy and dairy", {"peanut", "tree_nut", "soy", "dairy"}, set()),
        ("allergic to peanuts, get me some egg curry", {"peanut"}, set()),
        ("I'm not allergic to nuts", set(), set()),
        ("nobody here is allergic to egg, one egg biryani", set(), set()),
        ("don't you have egg biryani?", set(), set()),
        ("my kid is alergic to peanutts", {"peanut"}, set()),
        ("mujhe moongphali se allergy hai", {"peanut"}, set()),
        ("my mother is allergic to seafood", {"shellfish"}, {"fish"}),
        ("allergic to sesame and mustard", set(), {"sesame", "mustard"}),
        ("leave out the butter and cream", set(), set()),
        ("order 2 egg curries", set(), set()),
        ("shrimp is off limits for dad", {"shellfish"}, set()),
        ("no nuts, my niece is allergic", {"peanut", "tree_nut"}, set()),
    ],
)
def test_reading_allergies(message, known, unverified):
    assert allergies_in(message) == (known, unverified)


def test_reading_diets_and_unnamed_allergies():
    assert [diet_in(m) for m in ("she is vegetarian", "what is veg thali?", "I'm vegan")] == ["veg", None, "veg"]
    assert mentions_unnamed_allergy("my son has a food allergy")
    assert not mentions_unnamed_allergy("no allergies here") and not mentions_unnamed_allergy("a dosa")


def test_questions_about_contents_are_told_from_requests():
    assert asks_what_is_in("are there peanuts in the upma?", ["Rava Upma"])
    assert asks_what_is_in("any nuts in this one?", []) and asks_what_is_in("is the rava upma safe?", ["Rava Upma"])
    assert not asks_what_is_in("do you have egg biryani?", ["Rava Upma"])


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("It does not contain peanuts.", True), ("This dish is nut-free.", True),
        ("It is safe for your wife.", True), ("There are no nuts in it.", True),
        ("Your friend can eat this, there is no milk.", True),
        ("It is not safe for a nut allergy.", False), ("It contains peanuts.", False),
        ("Bhel puri isn't available for your diet and allergies.", False),
        ("I found several butter chicken options that are good.", False),
    ],
)  # fmt: skip
def test_promises_are_recognized(sentence, expected):
    assert is_assurance(sentence) is expected


@pytest.mark.parametrize(
    ("sentence", "dropped"),
    [
        ("Here are some options for your dad (all tree_nut free):", True),
        ("All of these leave out nuts.", True), ("These respect your allergy.", True),
        ("Zero gluten here!", True), ("Should be alright, no traces.", True),
        ("Want the tree_nut free one?", True), ("Idli has neither milk nor wheat, no milk.", True),
        ("Here is the Peanut Chikki.", False), ("I found some egg biryani options.", False),
        ("Which allergens should I avoid?", False), ("The paneer tikka costs less.", False),
        ("I can't add that because of your peanut allergy.", False),
    ],
)  # fmt: skip
def test_only_the_app_speaks_of_allergens(sentence, dropped):
    assert speaks_of_allergens(sentence, ["Peanut Chikki (Large)"]) is dropped


def test_false_statements_about_contents_are_recognized():
    known = {"Rava Upma": {"gluten", "tree_nut"}}
    assert claims_wrong_content("Rava Upma contains dairy.", known)
    assert not claims_wrong_content("Rava Upma contains tree nuts.", known)


@pytest.mark.parametrize(
    ("message", "total", "price", "lowest"),
    [
        ("a salad, 300 max", 300, None, None), ("4 biryanis, 1.5k max", 1500, None, None),
        ("I only have two hundred and fifty rupees", 250, None, None),
        ("a main course between 300 and 400 rupees", 400, 400, 300),
        ("two dosas max", None, None, None), ("within 40 minutes", None, None, None),
    ],
)  # fmt: skip
def test_reading_spending_limits(message, total, price, lowest):
    limits = Limits().updated(message)
    assert (limits.max_total, limits.max_price, limits.min_price) == (total, price, lowest)


def test_reading_quantities():
    dosa, idli = "Masala Dosa (Combo)", "Idli Sambar"
    assert stated_quantity("two masala dosas, not more than 600", dosa) == 2
    assert stated_quantity("one dosa and three idli sambar", idli) == 3
    assert stated_quantity("a dosa within 40 minutes for 2 people", dosa) is None


# Protection of the service


def test_health_needs_the_database(client, monkeypatch):
    assert client.get("/api/health").json() == {"status": "ok"}
    from app import main

    def down():
        raise main.OperationalError("select", {}, Exception("down"))

    monkeypatch.setattr(main, "new_session", down)
    assert client.get("/api/health").status_code == 503
    assert client.get("/api/live").status_code == 200


def test_security_headers_and_body_limit(client, shopper):
    headers = client.get("/api/health").headers
    assert headers["x-content-type-options"] == "nosniff" and headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"
    user = shopper()
    big = b'{"message": "' + b"a" * 70_000 + b'"}'
    for content in (big, iter([big])):  # With and without a declared length
        response = client.post("/api/chat", headers=user.headers, content=content)
        assert response.status_code == 413 and response.headers["x-frame-options"] == "DENY"


def test_one_address_cannot_try_many_accounts(client):
    codes = [
        client.post("/api/auth/login", json={"email": f"p{n}@example.com", "password": "x" * 12}).status_code
        for n in range(52)
    ]
    assert codes[:50] == [401] * 50 and codes[50:] == [429, 429]


def test_one_user_cannot_flood_the_chat(diner, monkeypatch):  # noqa: F811
    monkeypatch.setattr(rate_limit, "chat_messages", rate_limit.RateLimiter(3, 60))
    user, other = diner(), diner()
    codes = [user.web.post("/api/chat", json={"message": "hi"}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    assert other.web.post("/api/chat", json={"message": "hi"}).status_code == 200
