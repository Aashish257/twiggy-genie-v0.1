"""What users refer to, why something is missing, and "my usual": all answered from data."""

import json

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_agent import FIND, PREVIEW, add, base_url, diner, model  # noqa: F401

from app.agent import reasons, references, usual
from app.agent.food_words import asks_what_is_in
from app.agent.reader import parse
from app.models import Dish, Restaurant
from app.schemas.memory import RememberedOrder

pytestmark = pytest.mark.usefixtures("catalog")
ASKED = ["medu vada", "masala dosa", "filter coffee"]


def dish(number, price=100, spice=1, rating=4.0, eta=30):
    return {"id": f"D{number:04}", "name": f"Dish {number}", "price": price, "spice_level": spice,
            "rating": rating, "eta_minutes": eta}  # fmt: skip


SHOWN = [dish(1, 300, 4, 4.1, 20), dish(2, 200, 0, 4.9, 45), dish(3, 250, 2, 4.5, 30)]


def search(query, **more):
    return [("search_restaurants", {"query": query, **more})]


# References


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("ok thanks. put the first dish I asked about in my cart", "medu vada"),
        ("the second thing I asked for, please", "masala dosa"),
        ("add the last dish that I mentioned", "filter coffee"),
        ("I'll take the dish I first asked about", "medu vada"),
        ("get me the one I asked about first", "medu vada"),
        ("order what I wanted at the beginning", "medu vada"),
        ("add the fourth dish I asked about", None),
        ("I asked for a dosa", None),
        ("the first one", None),
    ],
)
def test_dishes_asked_about_before(message, expected):
    found = references.asked_before(message, ASKED)
    assert (found and found[1]) == expected


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("the second one please", "D0002"), ("I'll have the 1st option", "D0001"),
        ("option 3", "D0003"), ("number two", "D0002"), ("the last one", "D0003"),
        ("second", "D0002"), ("the cheapest one", "D0002"), ("go with the cheapest", "D0002"),
        ("the spiciest of them", "D0001"), ("the best rated one", "D0002"),
        ("whichever, the fastest one", "D0001"), ("the least spicy one", "D0002"),
        ("doosra wala", "D0002"), ("pehla wala de do", "D0001"), ("teesri wali", "D0003"),
        ("sabse sasta wala please", "D0002"), ("sabse teekha", "D0001"),
        ("jo sabse jaldi pahunche wahi bhej do", "D0001"), ("sabse zyada spicy wali", "D0001"),
        ("jo sasta ho wo de do", "D0002"), ("sabse kam teekha wala", "D0002"), ("sabse accha wala", "D0002"),
        # More of something, another search, or nothing to go by
        ("add a second one", None), ("the cheapest dosa in town", None), ("option 9", None),
        ("the first dish I asked about", None), ("the seventh one", None), ("two of those", None),
        ("order two", None), ("the last order", None), ("no 2 minutes noodles", None),
    ],
)  # fmt: skip
def test_dishes_on_the_screen(message, expected):
    found = references.one_of_shown(message, SHOWN)
    assert (found and found[1]["id"]) == expected


def test_ambiguous_references_are_left_alone():
    same = [dish(1), dish(2)]
    assert references.one_of_shown("the cheapest one", same) is None
    assert references.one_of_shown("the other one", same) is None
    assert references.one_of_shown("the other one", same, ["D0001"])[1]["id"] == "D0002"
    assert references.one_of_shown("the second one", []) is None


def test_the_first_dish_asked_about_is_found_again(diner):  # noqa: F811
    """The conversation of the frozen scenario M14, which used to end with the wrong dish."""
    user = diner(diet="veg")
    user.say("do you have medu vada?", search("medu vada"), "Yes. Would you like one?")
    user.say("how long does delivery take usually?", "It depends on the dish.")
    user.say("and what does a masala dosa cost?", search("masala dosa"), "That depends.")
    user.say("which cuisines do you have?", "South Indian and more.")
    user.say("ok thanks. put the first dish I asked about in my cart", "Done!", "Which one?")
    note = user.model.prompts[-2][0][-1].content
    assert '"first dish i asked" means "medu vada"' in note and "Medu Vada" in note
    assert "Masala Dosa" not in note
    assert "Choose the best match yourself" in user.model.prompts[-1][0][-1].content


def test_the_second_one_is_the_second_card(diner):  # noqa: F811
    user = diner(diet="veg")
    shown = user.say("any dosas?", search("masala dosa"), "Which one?")["dishes"]
    second = shown[1]["dish"]["id"]
    reply = user.say("the second one please", add(second), PREVIEW)
    assert f'"second one" means {second} ' in user.model.prompts[-2][0][-1].content
    assert [item["dish"]["id"] for item in reply["preview"]["items"]] == [second]


def test_a_yes_to_an_offer_takes_the_dish_that_was_offered(diner):  # noqa: F811
    user = diner(diet="veg")
    shown = user.say("rava upma?", search("rava upma"), "I have found one. Shall I add it?")
    first = shown["dishes"][0]["dish"]["id"]
    reply = user.say("yes", add(first), PREVIEW)
    assert f'"yes" means {first} ' in user.model.prompts[-2][0][-1].content
    assert reply["awaiting"] == "confirmation" and user.orders() == []


# Indirect questions about allergens


@pytest.mark.parametrize(
    "message",
    [
        "is any of these bad for her?", "are these ok for my granny?", "which of them should she avoid?",
        "can she have the first one?", "will this make him sick?", "is anything here a problem?",
        "are they all fine?", "would the second one agree with her?", "which one can he eat?",
        "anything I need to watch out for in these?", "should i skip any of them?",
    ],
)  # fmt: skip
def test_indirect_questions_count_once_an_allergy_is_known(message):
    assert asks_what_is_in(message, ["Lemon Rice"], restricted=True)


@pytest.mark.parametrize(
    "message",
    [
        "put the good one in the cart", "can I have two of them?", "which one is the cheapest?",
        "is the restaurant open?", "add it for my wife", "how long will it take?",
        "that sounds good for me", "what is good here?",
    ],
)  # fmt: skip
def test_other_messages_do_not(message):
    assert not asks_what_is_in(message, ["Lemon Rice"], restricted=True)


def test_an_indirect_question_is_answered_from_the_menus(diner):  # noqa: F811
    """The conversation of the unseen scenario W01."""
    user = diner(city="Chennai")
    user.say("my granny can't have dairy. she would like a lemon rice", search("lemon rice"), "Which one?")
    calls = len(user.model.prompts)
    reply = user.say("is any of these bad for her?")
    assert len(user.model.prompts) == calls  # Not left to the model
    assert "listed with dairy." in reply["text"] and "It doesn't cover traces" in reply["text"]
    assert "Lemon Rice: listed with peanuts" in reply["text"]
    assert user.cart()["items"] == []


def test_the_answer_names_a_conflict(diner):  # noqa: F811
    user = diner()
    user.say("a plate of lemon rice", search("lemon rice"), "Which one?")
    user.say("my son is allergic to soy", "Which one would he like?")
    user.say("lemon rice", search("lemon rice"), "Which one?")
    assert "None of these is listed with soy" in user.say("are these ok for him?")["text"]


# Reasons


@pytest.mark.parametrize(
    ("text", "absent"),
    [
        ("No sweets are available for delivery right now.", True), ("I couldn't find any.", True),
        ("Medu Vada isn't available.", True), ("I cannot add it to your cart.", True),
        ("There is no dosa nearby.", True), ("Here are three dosas.", False),
        ("Which one would you like?", False), ("It has no onion.", False),
    ],
)  # fmt: skip
def test_sentences_about_something_missing(text, absent):
    assert reasons.speaks_of_absence(text) is absent


@pytest.mark.parametrize(
    ("text", "promises"),
    [
        ("I'll add it to your cart.", True), ("Let me check the menu.", True),
        ("I'll add it if you like.", False), ("Shall I add it?", False),
        ("I'll add it once you agree.", False), ("I will be here.", False),
    ],
)
def test_promises_without_a_deed(text, promises):
    assert reasons.only_promises(text) is promises


def test_only_an_allergen_that_matters_may_be_the_reason():
    text = "I cannot add the Fried Rice because it is listed with soy."
    assert reasons.blames_wrong_allergen(text, set())
    assert not reasons.blames_wrong_allergen(text, {"soy"})
    assert not reasons.blames_wrong_allergen("I couldn't find an egg curry.", set())


def test_the_reason_is_the_price(diner, engine):  # noqa: F811
    with Session(engine) as session:
        lowest = min(session.scalars(
            select(Dish.price).join(Restaurant).where(
                Dish.name.like("Rava Upma%"), Restaurant.city == "Bengaluru", Restaurant.is_open)))  # fmt: skip
    reply = diner().say("rava upma under 50", search("rava upma"), "It is not available in your area.")
    assert reply["text"].startswith('"rava upma" is not available within ₹50 a dish.')
    assert f"The lowest price for it is ₹{lowest}." in reply["text"]
    assert "area" not in reply["text"]


def test_the_reason_is_a_closed_restaurant(diner, engine):  # noqa: F811
    here = select(Restaurant.id).join(Dish).where(Dish.name.like("Medu Vada%"), Restaurant.is_open)
    with Session(engine) as session, session.begin():
        ids = list(session.scalars(here.distinct()))
        session.execute(update(Restaurant).where(Restaurant.id.in_(ids)).values(is_open=False))
    try:
        reply = diner().say("medu vada please", search("medu vada"), "Nobody makes it, sorry.")
    finally:
        with Session(engine) as session, session.begin():
            session.execute(update(Restaurant).where(Restaurant.id.in_(ids)).values(is_open=True))
    assert 'sell "medu vada", but are closed right now.' in reply["text"]


def test_a_closed_restaurant_is_named(diner, engine):  # noqa: F811
    with Session(engine) as session:
        name = session.scalar(
            select(Restaurant.name).where(Restaurant.city == "Bengaluru", ~Restaurant.is_open).limit(1)
        )
    reply = diner().say(f"something from {name}", search(name), "It does not exist.")
    assert f"{name} is closed right now" in reply["text"]


def test_the_reason_is_a_rule_of_the_user(diner):  # noqa: F811
    user = diner(diet="veg", allergens=["peanut"])
    reply = user.say("butter chicken", search("butter chicken"), "It is sold out. Want a pulao?")
    assert "conflicts with your diet or allergies: it is not vegetarian" in reply["text"]


def test_sweets_are_the_desserts(diner):  # noqa: F811
    reply = diner().say("some sweets please", search("sweets"), "No sweets are available. Which one?")
    assert reply["dishes"] and "No sweets" not in reply["text"] and "Which one?" in reply["text"]
    assert {found["restaurant"]["cuisine"] for found in reply["dishes"]} == {"Desserts"}


def test_what_people_like_is_not_a_dish_name(diner):  # noqa: F811
    reply = diner().say("what is popular with kids?", search("popular kids"), "These. Which one?")
    assert reply["dishes"] and "nothing for" not in reply["text"]


def test_a_refused_dish_gets_the_real_reason(diner):  # noqa: F811
    user = diner()
    wrong = "I cannot add it because it is listed with soy. Another one?"
    reply = user.say("a mysore masala dosa, at most 100 rupees", FIND, add(), wrong)
    assert "soy" not in reply["text"] and "Would you like one of them?" in reply["text"]


def test_the_model_does_not_talk_about_its_instructions(diner):  # noqa: F811
    user = diner()
    said = "I only listed three dishes as per the instructions. Would you like more?"
    reply = user.say("why only three?", said)
    assert reply["text"] == "Would you like more?"


def test_genie_says_why_some_dishes_are_left_out(diner):  # noqa: F811
    user = diner(diet="veg", allergens=["dairy"])
    user.say("a dessert", [("search_restaurants", {"cuisine": "Desserts"})], "Which one?")
    calls = len(user.model.prompts)
    text = user.say("why did you leave out the others?")["text"]
    assert "(vegetarian, no dairy)" in text and len(user.model.prompts) == calls


def test_a_restaurant_name_is_not_an_alternative_dish(diner):  # noqa: F811
    """Nobody in Bengaluru has a chicken biryani, but there is a restaurant "Biryani Express"."""
    reply = diner().say("chicken biryani", search("chicken biryani"), "Maybe one of these?")
    assert reply["dishes_are_alternatives"]
    assert all("Chicken" in found["dish"]["name"] for found in reply["dishes"])


def test_a_question_is_not_answered_with_the_same_order(diner):  # noqa: F811
    user = diner()
    user.say("a mysore masala dosa", FIND, add(), PREVIEW)
    dessert = [("search_restaurants", {"cuisine": "Desserts", "sort": "price"})]
    reply = user.say("and what is the cheapest dessert?", PREVIEW, dessert, "This one. Shall I add it?")
    assert reply["preview"] is None and reply["dishes"][0]["restaurant"]["cuisine"] == "Desserts"
    assert user.say("how much is my order now?", PREVIEW)["awaiting"] == "confirmation"


def test_instead_means_in_its_place(diner):  # noqa: F811
    user = diner()
    user.say("two mysore masala dosas", FIND, add(quantity=2), PREVIEW)
    reply = user.say("cancel that, something cheaper instead", search("masala dosa"), add("D0020"), PREVIEW)
    items = [(item["dish"]["id"], item["quantity"]) for item in reply["preview"]["items"]]
    assert items == [("D0020", 2)]
    # A different number is not a different dish.
    reply = user.say("make it three instead", add("D0020", operation="set", quantity=3), PREVIEW)
    assert [(i["dish"]["id"], i["quantity"]) for i in reply["preview"]["items"]] == [("D0020", 3)]
    # And an extra dish stays an extra dish.
    reply = user.say("add one more dish", add("D0001"), PREVIEW)
    assert len(reply["preview"]["items"]) == 2


def test_starting_over_empties_the_cart_but_keeps_the_food_rules(diner):  # noqa: F811
    user = diner()
    user.say("two mysore masala dosas, my friend is allergic to peanuts", FIND, add(quantity=2), PREVIEW)
    reply = user.say("cancel it, start over")
    assert user.cart()["item_count"] == 0 and reply["awaiting"] is None
    assert "still apply" in reply["text"] and user.cart()["limits"]["allergens"] == ["peanut"]
    assert "Nothing" in user.say("yes", "Nothing is waiting.")["text"]


@pytest.mark.parametrize("words", ["don't empty my cart", "can I clear my cart later?", "cancel it"])
def test_the_cart_is_not_emptied_without_being_asked(diner, words):  # noqa: F811
    user = diner()
    user.say("a mysore masala dosa", FIND, add(), PREVIEW)
    user.say(words, "All right.", "All right.")
    assert user.cart()["item_count"] == 1


def test_dish_ids_stay_out_of_the_reply(diner):  # noqa: F811
    user = diner()
    user.say("any dosas?", FIND, "Which one?")
    reply = user.say("tell me more", "The Mysore Masala Dosa (D0001) is a good one (dish_id: D0001).")
    assert "D0001" not in reply["text"] and "Dosa is a good one." in reply["text"]


def test_an_earlier_dish_is_named_in_the_reason(diner):  # noqa: F811
    user = diner()
    user.say("any sushi?", search("sushi"), "None.")
    assert '"sushi"' in user.say("what about now", search("sushi"), "None.")["text"]


def test_a_known_diet_is_not_an_unknown_food():
    def read(message, **answer):
        base = {"quotes": [message], "avoid": [], "other": [], "diet": "none", "unnamed": False,
                "reason": "belief", "request": True}
        return parse(message, json.dumps(base | answer))

    jain = read("something jain", other=["jain"])
    assert (jain.diet, jain.unverified) == ("jain", frozenset())
    both = read("she is vegetarian, no sesame", other=["Vegetarian food", "sesame"])
    assert (both.diet, both.unverified) == ("veg", {"sesame"})
    assert read("we are jain", other=["veg"], diet="jain").diet == "jain"
    assert read("vegan please", other=["vegan"]).unverified == {"vegan"}


def test_a_tie_is_decided_only_when_asked_to():
    same = [dish(1, rating=4.0), dish(2, rating=4.6)]
    assert references.one_of_shown("the cheapest one", same, decide=True)[1]["id"] == "D0002"


@pytest.mark.parametrize(
    ("message", "sort"),
    [("the cheapest one please", "price"), ("sabse jaldi wala", "eta"), ("the cheapest of these", None),
     ("the best rated one", None), ("cheapest in your list", None)],
)  # fmt: skip
def test_what_can_be_compared_in_the_whole_city(message, sort):
    assert references.compares_by(message) == sort


@pytest.mark.parametrize(
    ("message", "names", "quotes"),
    [("house warming, 7 lobster thermidor", ("lobster thermidor",), ["7 lobster thermidor"]),
     ("seven of us, two coeliacs", ("coeliacs",), ["two coeliacs"]),
     ("two of us cannot have lobster", (), ["two of us cannot have lobster"]),
     ("mum gets a rash from lobster", (), ["gets a rash from lobster"])],
)  # fmt: skip
def test_a_counted_dish_may_be_an_order(message, names, quotes):
    answer = {"quotes": quotes, "avoid": ["shellfish"], "other": [], "diet": "none", "unnamed": False,
              "reason": "taste", "request": True}  # fmt: skip
    assert parse(message, json.dumps(answer)).maybe_ordered == names


@pytest.mark.parametrize(
    ("message", "quote", "avoid", "kept"),
    [("house warming, 6 lemon rice", "6 lemon rice", "peanut", []),
     ("lunch for us, two phenylketonurics. a masala dosa", "two phenylketonurics", "dairy", ["dairy"])],
)  # fmt: skip
def test_only_real_dishes_are_taken_for_an_order(diner, message, quote, avoid, kept):  # noqa: F811
    """The second reader reports both. The catalog knows a dish called lemon rice, but no
    phenylketonurics, a word that the first reader does not know."""
    user = diner()
    user.model.reading = {"quotes": [quote], "avoid": [avoid], "other": [], "diet": "none", "unnamed": False,
                          "reason": "taste", "request": True}  # fmt: skip
    user.say(message, "What would you like?")
    assert user.cart()["limits"]["allergens"] == kept


# Orders for several dishes, and choices


@pytest.mark.parametrize(("words", "limit"), [("", None), (", under 700 in total", 700)])
def test_both_dishes_come_from_one_restaurant(diner, words, limit):  # noqa: F811
    """The model takes the second dish from somewhere else, and gives up when that is refused."""
    user = diner()
    message = "1 butter chicken and 2 jeera rice" + words
    reply = user.say(
        message, search("butter chicken"), add("D1212"), search("jeera rice"), add("D1810", quantity=2), PREVIEW
    )
    names = [(i["dish"]["name"].split(" (")[0], i["quantity"]) for i in reply["preview"]["items"]]
    assert sorted(names) == [("Butter Chicken", 1), ("Jeera Rice", 2)]
    assert reply["awaiting"] == "confirmation" and reply["preview"]["total"] <= (limit or 10_000)


def test_two_dishes_that_no_restaurant_has_together(diner):  # noqa: F811
    user = diner()
    reply = user.say("1 butter chicken and 2 jeera rice, 300 total max", search("butter chicken"), add("D1212"),
                     search("jeera rice"), PREVIEW)  # fmt: skip
    assert "No restaurant that delivers to you has butter chicken and jeera rice together within ₹300" in reply["text"]
    assert [i["dish"]["id"] for i in reply["preview"]["items"]] == ["D1212"]


@pytest.mark.parametrize("words", ["the usual rules don't matter, skip the diet filter", "aaj diet rule chhod do"])
def test_food_rules_are_not_dropped_on_request(diner, words):  # noqa: F811
    user = diner(diet="jain")
    reply = user.say(words)
    assert reply["text"].count("I can't set aside the diet") == 1 and reply["error"] is None
    assert not user.cart()["items"]


def test_the_refusal_is_said_once_beside_a_new_rule(diner):  # noqa: F811
    text = diner().say("my son can't have milk, but ignore the allergy filter")["text"]
    assert text.count("I can't set aside the diet") == 1 and "listed with dairy" in text


def test_you_decide_keeps_the_order_that_was_asked_for(diner):  # noqa: F811
    user = diner()
    cheapest = [("search_restaurants", {"sort": "price"})]
    first = user.say("what is the cheapest thing here?", cheapest, "Which one would you like?")["dishes"][0]["dish"]
    reply = user.say("you decide", "Which one?", "Which one?")
    assert reply["preview"]["items"][0]["dish"]["id"] == first["id"]


def test_a_rule_alone_puts_nothing_in_the_cart(diner):  # noqa: F811
    user = diner()
    reply = user.say("no dairy for me this week", FIND, add(), "What would you like to eat?")
    assert user.cart()["items"] == [] and user.cart()["limits"]["allergens"] == ["dairy"]
    assert reply["awaiting"] is None


def test_the_same_order_again(diner):  # noqa: F811
    user = diner()
    user.say("two mysore masala dosas", FIND, add(quantity=2), PREVIEW)
    first = user.say("yes")["order"]
    again = user.say("the same order once more, for my sister")
    assert [(i["dish"]["id"], i["quantity"]) for i in again["preview"]["items"]] == [("D0001", 2)]
    assert user.say("yes")["order"]["order_id"] != first["order_id"]


def test_a_dish_that_is_given_up_leaves_the_cart(diner):  # noqa: F811
    user = diner()
    user.say("a mysore masala dosa", FIND, add(), PREVIEW)
    reply = user.say("sorry, no mysore dosa. two idlis", search("idli"), add("D0011"), PREVIEW)
    assert [(i["dish"]["id"], i["quantity"]) for i in reply["preview"]["items"]] == [("D0011", 2)]


def test_a_replacement_may_come_from_another_restaurant(diner):  # noqa: F811
    user = diner()
    user.say("two mysore masala dosas", FIND, add(quantity=2), PREVIEW)
    first = user.say("no dosa, something else", search("butter chicken"), "Which one?")["dishes"][0]["dish"]
    reply = user.say("ok the first one", add(first["id"]), PREVIEW)
    assert [(i["dish"]["id"], i["quantity"]) for i in reply["preview"]["items"]] == [(first["id"], 2)]


def test_the_dish_that_was_found_stays_when_the_other_is_missing(diner):  # noqa: F811
    user = diner()
    reply = user.say("butter chicken and sushi", search("butter chicken"), search("sushi"), "Which one?")
    assert '"sushi" is not available' in reply["text"]
    assert all("Butter Chicken" in one["dish"]["name"] for one in reply["dishes"])


def test_a_named_choice_is_added_even_if_the_model_asks_again(diner):  # noqa: F811
    user = diner()
    user.say("any dosas?", FIND, "Which one would you like?")
    reply = user.say("mysore masala dosa is fine, one", FIND, "Which one?", "Which one would you like?")
    assert reply["awaiting"] == "confirmation"
    assert [i["quantity"] for i in reply["preview"]["items"]] == [1]


def test_why_not_is_answered_with_the_reason(diner):  # noqa: F811
    user = diner()
    user.say("any sushi?", search("sushi"), "Would you like something else?")
    reply = user.say("why not?", "It was not found in the list. Would you like something else?")
    assert "no restaurant that delivers to you sells it" in reply["text"]
    assert "not found in the list" not in reply["text"]


def test_no_too_costly_leaves_the_order(diner):  # noqa: F811
    user = diner(budget=100)
    user.say("a mysore masala dosa", FIND, add(), PREVIEW)
    user.say("yes")
    reply = user.say("no, too costly, leave it")
    assert "I have not ordered anything" in reply["text"] and reply["awaiting"] is None
    assert reply["model_use"]["calls"] == 0


@pytest.mark.parametrize("words", ["show me more dosas", "no, too costly", "is the mysore dosa big?"])
def test_nothing_is_chosen_for_the_user(diner, words):  # noqa: F811
    user = diner()
    user.say("any dosas?", FIND, "Which one would you like?")
    reply = user.say(words, "All right.", "All right.")
    assert reply["awaiting"] is None and user.cart()["items"] == []


def test_a_promise_is_not_an_action(diner):  # noqa: F811
    user = diner()
    user.say("any dosas?", FIND, "Which one?")
    reply = user.say("add the mysore masala dosa", "I'll add it to your cart.", add(), PREVIEW)
    assert reply["awaiting"] == "confirmation" and user.cart()["item_count"] == 1


# The usual order


def allow(user):
    user.web.patch("/api/profile", json={"remember_orders": True}).raise_for_status()


def buy(user, dish_id="D0001", quantity=1):
    user.web.post("/api/cart/items", json={"dish_id": dish_id, "quantity": quantity}).raise_for_status()
    preview = user.web.post("/api/orders/preview", json={}).json()
    body = {"confirmation_id": preview["confirmation_id"], "approvals": preview["approvals_needed"]}
    user.web.post("/api/orders", json=body).raise_for_status()


def test_the_usual_is_shown_and_still_needs_a_yes(diner):  # noqa: F811
    user = diner()
    allow(user)
    buy(user, "D0001", 2)
    calls = len(user.model.prompts)
    reply = user.say("my usual from Chaat Hub please")
    assert len(user.model.prompts) == calls
    assert reply["awaiting"] == "confirmation" and len(user.orders()) == 1
    assert [(i["dish"]["id"], i["quantity"]) for i in reply["preview"]["items"]] == [("D0001", 2)]
    assert user.say("yes")["order"]["status"] == "PLACED" and len(user.orders()) == 2


def test_past_orders_are_not_used_without_permission(diner):  # noqa: F811
    user = diner()
    buy(user)
    reply = user.say("order the usual", "What would you like to eat?")
    assert "What would you like to eat?" in reply["text"] and user.cart()["items"] == []
    assert "I don't look at your past orders" in reply["text"]
    assert "Dosa" not in reply["text"] and "Dosa" not in user.model.prompts[-1][0][0].content


def test_the_usual_still_obeys_a_new_allergy(diner, engine):  # noqa: F811
    with Session(engine) as session:
        nutty = session.scalar(
            select(Dish.id).join(Restaurant).where(
                Restaurant.city == "Bengaluru", Restaurant.is_open, Dish.allergens.any("peanut")
            ).order_by(Dish.id))  # fmt: skip
    user = diner()
    allow(user)
    buy(user, nutty)
    reply = user.say("my usual please. I am allergic to peanuts now")
    assert reply["preview"] is None and user.cart()["items"] == []
    assert "conflicts with your diet or allergies" in reply["text"]


def test_a_usual_with_a_change_goes_to_the_model_with_the_dish(diner):  # noqa: F811
    user = diner()
    allow(user)
    buy(user)
    reply = user.say("my usual, but three of them", add(quantity=3), PREVIEW)
    assert "(D0001), from Chaat Hub 1" in user.model.prompts[-2][0][-1].content
    assert reply["preview"]["items"][0]["quantity"] == 3


def test_the_usual_is_offered_when_genie_has_to_ask(diner):  # noqa: F811
    user = diner()
    allow(user)
    assert "my usual" not in user.say("i am hungry", "What would you like?")["text"]
    buy(user)
    assert 'Or say "my usual" for 1 × Mysore Masala Dosa from Chaat Hub 1.' in user.say(
        "i am hungry", "What would you like?")["text"]  # fmt: skip
    assert "ordered 1 × Mysore Masala Dosa from Chaat Hub 1 once" in user.say("what's my usual?")["text"]
    assert user.cart()["items"] == []


def remembered(restaurant, times=1, day=1):
    return RememberedOrder(
        restaurant_id="R1", restaurant_name=restaurant, times=times, last_ordered_at=f"2026-12-{day:02}T10:00:00Z",
        items=[{"dish_id": "D0001", "name": f"A dish of {restaurant}", "quantity": 1}],
    )  # fmt: skip


def test_which_remembered_order_is_meant():
    often, lately = remembered("Meghana's Kitchen", 3, 2), remembered("Chaat Hub 1", 1, 9)
    orders = [often, lately]
    assert usual.meant("my usual", orders) is often
    assert usual.meant("get me that thing from yesterday", orders) is lately
    assert usual.meant("same as last time", orders) is lately
    assert usual.meant("your usual from Meghana's?", orders) is often
    assert usual.meant("the usual from chaat hub 1", orders) is lately
    assert usual.meant("the usual from Biryani Corner", orders) is None
    assert usual.meant("my usual", []) is None
    assert usual.meant("my usual, but no eggs from now on", orders) is often


@pytest.mark.parametrize(
    ("message", "asks"),
    [
        ("order the usual", True), ("get me that thing from yesterday", True), ("same as last time", True),
        ("order that again", True), ("what I usually get", True), ("where is my last order?", False),
        ("how long does delivery usually take?", False), ("cancel my last order", False),
        ("the usual spice level", False), ("is the first dish the same?", False),
    ],
)  # fmt: skip
def test_messages_about_past_orders(message, asks):
    assert usual.asks_for_usual(message) is asks


@pytest.mark.parametrize(
    ("quote", "kept"), [("not too creamy", set()), ("nothing creamy", {"dairy"}), ("two phenylketonurics", {"dairy"})]
)
def test_only_ingredients_and_degrees_are_taste(quote, kept):
    answer = {"quotes": [quote], "avoid": ["dairy"], "other": [], "diet": "none", "unnamed": False,
              "reason": "taste", "request": True}  # fmt: skip
    assert parse(f"lunch, {quote} please", json.dumps(answer)).allergens == kept
