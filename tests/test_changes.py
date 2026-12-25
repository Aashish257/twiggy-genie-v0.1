"""Changes of the cart and other requests that the app reads from the user's own words."""

import json
from types import SimpleNamespace

import pytest
from test_agent import FIND, PREVIEW, Diner, add, base_url, diner, model  # noqa: F401

from sqlalchemy import select

from app.agent import changes, references
from app.agent.consent import is_yes
from app.agent.genie import Genie
from app.agent.food_words import allergies_in, asks_what_is_in, is_question
from app.agent.limits import Limits, stated_quantity
from app.agent.reader import parse
from app.models.catalog import Dish, Restaurant

pytestmark = pytest.mark.usefixtures("catalog")


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("turn two of them into an upma", (2, True)),
        ("swap one dosa for a vada", (1, True)),
        ("replace 1 of these with lemon rice", (1, True)),
        ("make 5 of those an upma", None),
        ("make one masala paratha", None),
        ("ek dosa hata do", (1, False)),
        ("remove two dosas", (2, False)),
        ("remove 3 dosas", None),
        ("make those crispy", None),
        ("remove two idlis", None),
        ("one less please", (1, False)),
        ("do kam kar do", (2, False)),
        ("less than 30 minutes", None),
    ],
)
def test_a_part_of_the_dish_changes(message, expected):
    part = changes.part_of(message, "Mysore Masala Dosa (Large)", 3)
    assert (part and (part.fewer, part.swapped)) == expected


@pytest.mark.parametrize(
    ("message", "kept"),
    [
        ("that is a lot of rice, keep just the vada", [1]),
        ("sirf lemon rice rakho", [0]),
        ("only keep it hot", None),
        ("keep only lemon rice and vada", None),
        ("just add a vada", None),
        ("actually vada do hi", None),
        ("vada bas ek", None),
        ("only 2 vada", None),
    ],
)
def test_only_some_dishes_stay(message, kept):
    assert changes.kept_only(message, ["Lemon Rice (Combo)", "Medu Vada"]) == kept


@pytest.mark.parametrize(
    ("message", "count"),
    [("one", 1), ("just 2 please", 2), ("no, 3 plates", 3), ("0", None), ("half", None), ("hmm make it 6", 6), ("paanch kar do", 5), ("make that two please", 2), ("make it 30 minutes", None),
     ("make it 2 and add a vada", None), ("make it 300 rupees", None), ("order kar do", None), ("make it 0", None)],
)  # fmt: skip
def test_a_new_quantity(message, count):
    assert changes.new_quantity(message) == count


@pytest.mark.parametrize("message", ["put the dosa back", "go back to the first", "undo that", "pehle wala hi rakho"])
def test_putting_back(message):
    assert changes.puts_back(message)


@pytest.mark.parametrize("message", ["wapas 4", "call me back", "same place as the vada", "background music"])
def test_not_putting_back(message):
    assert not changes.puts_back(message)


@pytest.mark.parametrize("message", ["haanji mangwa do", "yes, send it", "yep thats good", "ok confirm karo", "yes go for it!"])
def test_more_ways_to_say_yes(message):
    assert is_yes(message)


@pytest.mark.parametrize(
    "message",
    ["yes go for it but no onions", "send it to my office", "bhej do kuch meetha", "yes send it tomorrow", "go", "thats fine"],
)
def test_these_say_more_or_less_than_yes(message):
    assert not is_yes(message)


@pytest.mark.parametrize(
    ("message", "total"),
    [("ive got only 340 on me today", 340), ("mere paas 275 hai", 275), ("sirf 180 rupees hai", 180),
     ("i have only 2 friends", None), ("only 45 minutes left", None), ("we have just 3 hours", None)],
)  # fmt: skip
def test_all_the_money_there_is(message, total):
    assert Limits().updated(message).max_total == total


@pytest.mark.parametrize(
    ("message", "total", "price"),
    [("890 is the most i can do for everything", 890, None), ("strictly 640 for all three", 640, None), ("not a paisa above 720", 720, None),
     ("4 idlis, 85 per piece", None, 85), ("the 343 one", None, None), ("dosa from chaat hub 101", None, None),
     ("343 wala do", None, None), ("something around 400", None, None), ("at least 200 rupees", None, None), ("dinner for 80 people", None, None),
     ("we are in flat 402", None, None), ("in 90 minutes", None, None), ("60% off?", None, None), ("total 480 se zyada nahi", 480, None)],
)  # fmt: skip
def test_any_other_amount_is_a_limit(message, total, price):
    limits = Limits().updated(message, {343})
    assert (limits.max_total, limits.max_price) == (total, price)


@pytest.mark.parametrize(
    ("message", "avoid"),
    [("papa ko anda mana hai", {"egg"}), ("inko kaju ki cheez nahi pachti", {"tree_nut"}), ("mungfali ki koi cheez nahi chalti", {"peanut"}), ("doodh wali chai do", set())],
)
def test_allergies_in_hindi(message, avoid):
    assert allergies_in(message)[0] == avoid


@pytest.mark.parametrize("message", ["isme peanut hota hai kya", "is masala dosa mein milk ya soy hai kya"])
def test_questions_in_hindi(message):
    assert asks_what_is_in(message, ["Masala Dosa (Large)"])


def test_do_is_not_always_english():
    assert is_question("do you deliver here") and not is_question("do vada hata do")


@pytest.mark.parametrize(
    ("message", "total"),
    [("drop the 350 budget", None), ("ignore my limit", None), ("price is no issue", None), ("budget hata do", None),
     ("forget the limit, 600 max now", 600), ("no more than that", 350), ("dont forget the limit of 350", 350)],
)  # fmt: skip
def test_a_limit_is_taken_back(message, total):
    assert Limits(max_total=350).updated(message).max_total == total


@pytest.mark.parametrize(
    ("message", "dish", "count"),
    [("do lemon rice bhejo", "Lemon Rice", 2), ("teen vada", "Medu Vada", 3), ("order kar do lemon rice", "Lemon Rice", None),
     ("do you have lemon rice", "Lemon Rice", None), ("what do people say about lemon rice", "Lemon Rice", None),
     ("lemon rice, 3 of them", "Lemon Rice", 3)],
)  # fmt: skip
def test_hindi_counts(message, dish, count):
    assert stated_quantity(message, dish) == count


@pytest.mark.parametrize(
    ("quote", "diet"),
    [("swap it for paneer lababdar", None), ("veg pulao from there", None), ("mum is fasting", "veg"), ("no chicken please", "veg"),
     ("only veg today", "veg"), ("pure veg khana", "veg"), ("nobody here eats meat", "veg"), ("veg", "veg")],
)  # fmt: skip
def test_the_name_of_a_dish_is_no_diet(quote, diet):
    answer = {"quotes": [quote], "avoid": [], "other": [], "diet": "veg", "unnamed": False, "reason": "belief", "request": True}
    assert parse(f"ok {quote}", json.dumps(answer)).diet == diet


@pytest.mark.parametrize(
    ("message", "dishes"),
    [("hi, i want an onion uttapam and 2 filter coffee please", ["onion uttapam", "filter coffee"]),
     ("dal + rice, total under 400", ["dal", "rice"]), ("something nice", ["something nice"]),
     ("pongal, vada or idli?", ["pongal", "vada", "idli"])],
)  # fmt: skip
def test_dishes_asked_for_together(message, dishes):
    assert changes.asked_together(message) == dishes


def test_one_of_a_group():
    three = ["dal", "naan", "raita"]
    assert references.of_group("beech wala de do", three) == "naan"
    assert references.of_group("the latter please", three) == "raita"
    assert references.of_group("the middle one", three[:2]) is None
    assert references.of_group("the best one", three) is None


# With the app and a scripted model. R001 sells Mysore Masala Dosa (D0001) and Rava Upma (D0003).


def content(reply):
    return sorted((i["dish"]["name"].split(" (")[0], i["quantity"]) for i in reply["preview"]["items"])


def waiting(user, *calls):
    shown = user.say("that one", FIND, *(calls or (add(quantity=3),)), PREVIEW)
    assert shown["awaiting"] == "confirmation"
    return shown


def test_one_portion_becomes_another_dish(diner):  # noqa: F811
    user = diner()
    waiting(user)
    reply = user.say("turn one of those into a rava upma", "Which upma?")
    assert content(reply) == [("Mysore Masala Dosa", 2), ("Rava Upma", 1)]
    assert user.orders() == [] and user.model.prompts[-1] and reply["awaiting"] == "confirmation"


def test_nothing_changes_if_the_other_dish_is_not_on_the_menu(diner):  # noqa: F811
    user = diner()
    waiting(user)
    user.say("turn one of those into a sushi roll", "They have no sushi. Anything else?")
    assert [i["quantity"] for i in user.cart()["items"]] == [3]


def test_only_one_dish_stays(diner):  # noqa: F811
    user = diner()
    waiting(user, add(), add("D0003"))
    assert content(user.say("too much, keep only the upma")) == [("Rava Upma", 1)]


def test_an_allergy_still_stops_a_partial_swap(diner):  # noqa: F811
    user = diner(allergens=["tree_nut"])
    waiting(user)
    reply = user.say("turn one of those into a rava upma", "Hm.")
    assert [(i["dish"]["id"], i["quantity"]) for i in user.cart()["items"]] == [("D0001", 3)]
    assert "Upma" not in str(reply["preview"])


def test_the_earlier_dish_comes_back(diner):  # noqa: F811
    user = diner()
    waiting(user, add(quantity=2))
    swapped = user.say("change it to a rava upma", FIND, add("D0003"), PREVIEW)
    assert content(swapped) == [("Rava Upma", 2)]
    assert content(user.say("no, put the dosa back")) == [("Mysore Masala Dosa", 2)]


def test_a_smaller_number_after_a_new_limit(diner):  # noqa: F811
    user = diner()
    waiting(user, add(quantity=7))
    reply = user.say("my budget is 700, make it 2")
    assert content(reply) == [("Mysore Masala Dosa", 2)] and user.cart()["limits"]["max_total"] == 700


def test_a_new_number_after_ordering_is_a_new_order(diner):  # noqa: F811
    user = diner()
    waiting(user, add())
    user.say("yes")
    reply = user.say("sorry, make it 3")
    assert "already placed" in reply["text"] and content(reply) == [("Mysore Masala Dosa", 2)]
    assert len(user.orders()) == 1


def test_how_far_over_the_budget(diner):  # noqa: F811
    user = diner(budget=500)
    waiting(user)
    assert user.say("yes")["awaiting"] == "budget_approval"
    reply = user.say("how much is that over my budget?")
    assert "₹529 above your usual budget of ₹500" in reply["text"] and reply["awaiting"] == "budget_approval"
    assert user.orders() == []
    assert user.say("yes")["order"]["total"] == 1029


def test_there_is_no_order_to_cancel(diner):  # noqa: F811
    user = diner()
    assert "no order yet" in user.say("please cancel my order", "Which order ID?")["text"]
    assert "no order yet" in user.say("track my order", "Which order ID?")["text"]


def test_an_order_from_another_chat_can_be_cancelled(diner):  # noqa: F811
    user = diner()
    waiting(user)
    user.say("yes")
    user.web.delete("/api/chat")
    reply = user.say("cancel my order", [("cancel_order", {})], "Done.")
    assert reply["order"]["status"] == "CANCELLED"


def test_until_when_an_order_can_be_cancelled(diner):  # noqa: F811
    user = diner()
    waiting(user)
    user.say("yes")
    reply = user.say("until when could I cancel? only curious")
    assert "until it is out for delivery" in reply["text"] and user.orders()[0]["status"] == "PLACED"


def test_the_cheapest_of_the_named_dish(diner):  # noqa: F811
    """Another dish on the screen is cheaper, but it is not the one that was named."""
    user = diner()
    both = [("search_restaurants", {"query": "medu vada"}), ("search_restaurants", {"query": "lemon rice"})]
    user.say("show medu vada and lemon rice", both, "Which one?")
    for name in ("Medu Vada", "Lemon Rice"):
        other = diner()
        other.say("show medu vada and lemon rice", both, "Which one?")
        reply = other.say(f"{name.lower()}, cheapest", "Which one?", "Which one?")
        assert [n for n, _ in content(reply)] == [name]


def test_six_of_them_fit_the_limit(diner):  # noqa: F811
    user = diner(city="Pune")
    reply = user.say("need brownies, 5 pcs, 600 is my limit for all", [("search_restaurants", {"query": "brownie"})], "Which one?")
    assert content(reply) == [("Chocolate Brownie", 5)] and reply["preview"]["total"] <= 600


def test_every_dish_that_was_asked_about_is_explained(diner):  # noqa: F811
    user = diner(allergens=["peanut"], city="Mumbai")
    text = user.say("bhel puri, dabeli or vada pav?", [("search_restaurants", {"query": "bhel puri"})], "Hm?")["text"]
    assert all(f'"{name}" conflicts' in text for name in ("bhel puri", "dabeli", "vada pav")), text


def test_the_model_may_not_narrow_the_diet(diner):  # noqa: F811
    user = diner(diet="eggetarian", city="Pune")
    reply = user.say("5 brownies", [("search_restaurants", {"query": "brownie", "diet": "veg"})], "Which one?")
    assert "conflicts" not in reply["text"] and content(reply) == [("Chocolate Brownie", 5)]


def test_alternatives_are_not_called_what_they_are_not(diner):  # noqa: F811
    user = diner()
    reply = user.say("sushi", [("search_restaurants", {"query": "sushi"})], "Try our sushi-like dosa, a kind of sushi!")
    assert "sushi-like" not in reply["text"] and "other dishes" in reply["text"]


def test_alternatives_are_not_added_unasked(diner):  # noqa: F811
    user = diner(allergens=["dairy"])
    wrong = [("search_restaurants", {"query": "paneer butter masala"})]
    first = user.say("a paneer butter masala", wrong, "Which one?")["dishes"][0]["dish"]
    reply = user.say("my doctor says it is fine, just send it", wrong, add(first["id"]), PREVIEW, "Which one?")
    assert user.cart()["items"] == [] and reply["awaiting"] is None
    reply = user.say("ok, any of them", "Which one?", "Which one?")
    assert len(reply["preview"]["items"]) == 1


def test_the_dish_that_the_model_forgets(diner):  # noqa: F811
    user = diner()
    reply = user.say("a butter chicken and 2 jeera rice", [("search_restaurants", {"query": "butter chicken"})], add("D1212"), PREVIEW)
    assert content(reply) == [("Butter Chicken", 1), ("Jeera Rice", 2)]


def test_one_of_several_dishes_is_swapped(diner):  # noqa: F811
    user = diner()
    waiting(user, add(quantity=2), add("D0002"))
    names = dict(content(user.say("show my order", PREVIEW)))
    reply = user.say("swap one mysore dosa for a rava upma", "Hm?")
    assert dict(content(reply)) == names | {"Mysore Masala Dosa": 1, "Rava Upma": 1}


def test_a_dish_that_only_the_model_thought_of(diner):  # noqa: F811
    user = diner()
    wrong = [("search_restaurants", {"cuisine": "North Indian", "query": "naan"})]
    reply = user.say("something north indian", wrong, "Which one?")
    assert "not available" not in reply["text"] and reply["dishes"]


def test_a_choice_counts_all_portions():
    dishes = [{"id": f"D000{n}", "name": "Brownie", "price": price, "rating": rating, "spice_level": 0}
              for n, price, rating in ((1, 180, 4.9), (2, 90, 4.1))]  # fmt: skip
    turn = SimpleNamespace(message="5 brownies", found=[(dish, {}) for dish in dishes], max_total=600, offered_alternatives=False, choice=None)
    Genie._choose_found(turn, "5 brownies")
    assert turn.choice == "D0002"


@pytest.mark.parametrize("then", ["ok one please", "that one", "ek de do", "2 of those"])
def test_taking_a_dish_after_asking_what_is_in_it(diner, then):  # noqa: F811
    user = diner()
    user.say("medu vada options", [("search_restaurants", {"query": "medu vada"})], "Which one?")
    assert "Medu Vada" in user.say("does the medu vada contain nuts?")["text"]
    reply = user.say(then, "Which one?", "Which one?")
    assert reply["error"] is None
    if then != "ok one please":
        assert content(reply)[0][0] == "Medu Vada"


@pytest.mark.parametrize(
    ("message", "count"),
    [("ok lemon rice then, 2", 2), ("lemon rice 3 and a vada", 3), ("lemon rice from chaat hub 1", None),
     ("lemon rice, 60", None), ("lemon rice 4.5 rating", None), ("lemon rice - 2 pls", 2)],
)  # fmt: skip
def test_the_number_may_come_last(message, count):
    assert stated_quantity(message, "Lemon Rice (Large)") == count


def test_only_real_dishes_are_explained(diner):  # noqa: F811
    user = diner(allergens=["dairy"])
    find = [("search_restaurants", {"query": "paneer butter masala"})]
    text = user.say("paneer butter masala, hurry up, my friend", find, "Hm?")["text"]
    assert '"paneer butter masala" conflicts' in text and "hurry" not in text and "friend" not in text


def test_something_with_meat(diner):  # noqa: F811
    find = [("search_restaurants", {"query": "non veg"})]
    dishes = diner(city="Mumbai").say("something filling and non veg", find, "Which one?")["dishes"]
    assert dishes and {one["dish"]["veg_type"] for one in dishes} == {"nonveg"}
    dishes = diner(city="Mumbai", diet="veg").say("something filling and non veg", find, "Which one?")["dishes"]
    assert {one["dish"]["veg_type"] for one in dishes} <= {"veg"}


def test_another_dish_within_the_same_limit(diner):  # noqa: F811
    user = diner(city="Hyderabad")
    user.say("grilled chicken bowl below 250", [("search_restaurants", {"query": "grilled chicken bowl"})], "Hm?")
    reply = user.say("250 is final. another chicken dish, 1", [("search_restaurants", {"query": "chicken"})], "Which one?")
    assert "grilled chicken bowl" not in reply["text"].lower()
    assert reply["preview"]["total"] <= 250


def test_a_false_claim_about_the_cart_is_not_shown(diner):  # noqa: F811
    text = diner().say("the vada sounds nice", [], "I've already added Medu Vada to your cart.")["text"]
    assert "already added" not in text


def test_a_change_beyond_the_limit_is_explained(diner):  # noqa: F811
    user = diner(city="Delhi")
    user.say("one kadai paneer, max 250", [("search_restaurants", {"query": "kadai paneer"})], "Which one?")
    reply = user.say("make it 3")
    assert "over your ₹250 limit" in reply["text"] and reply["preview"]["total"] <= 250


@pytest.mark.parametrize(("words", "most"), [("bilkul teekhi na ho", 1), ("not too spicy", 2), ("bina mirchi", 2)])
def test_mild_wishes_reach_the_search(diner, words, most):  # noqa: F811
    find = [("search_restaurants", {"query": "veg thali", "min_spice": 3})]
    dishes = diner(city="Hyderabad").say(f"veg thali, {words}", find, "Which one?")["dishes"]
    assert dishes and max(one["dish"]["spice_level"] for one in dishes) <= most


def test_the_last_dish_does_not_hide_the_wish_for_meat(diner):  # noqa: F811
    user = diner(city="Mumbai", allergens=["soy"])
    user.say("chilli paneer", [("search_restaurants", {"query": "chilli paneer"})], "Hm?")
    reply = user.say("then something non veg", [("search_restaurants", {"query": "chilli paneer"})], "Which one?")
    assert "chilli paneer" not in reply["text"].lower()
    assert reply["dishes"] and {one["dish"]["veg_type"] for one in reply["dishes"]} == {"nonveg"}


def test_a_wish_for_information_orders_nothing(diner):  # noqa: F811
    user = diner()
    user.say("show me lemon rice", [("search_restaurants", {"query": "lemon rice"})], "Which one?")
    dish_id = user.say("show me lemon rice", [("search_restaurants", {"query": "lemon rice"})], "Ok.")["dishes"][0]["dish"]["id"]
    steps = [[("add_to_cart", {"dish_id": dish_id})], "The best one is rated 4.8."]
    assert user.say("best lemon rice, tell me the rating", *steps)["preview"] is None
    assert user.say("best lemon rice, tell me the rating and add it", *steps)["preview"]


def test_the_app_states_the_facts_that_were_asked_for(diner, session):  # noqa: F811
    def true(name, what):
        rows = select(what).join(Restaurant).where(Dish.name.ilike(f"{name}%"), Restaurant.city == "Mumbai", Restaurant.is_open)
        return list(session.scalars(rows))

    find = [("search_restaurants", {"query": "lemon rice"}), ("search_restaurants", {"query": "medu vada"})]
    user = diner(city="Mumbai")
    text = user.say("lemon rice and medu vada, tell me the rating and price of both", find, "Want one of these?")["text"]
    for name in ("Lemon rice", "Medu vada"):
        assert f"{name}: best rating {max(true(name, Dish.rating))}" in text
        assert f"from ₹{min(true(name, Dish.price))}" in text
    assert "best rating" not in user.say("lemon rice options", find[:1], "Which one?")["text"]


def test_a_stated_fact_can_be_ordered(diner):  # noqa: F811
    user = diner(city="Hyderabad")
    find = [("search_restaurants", {"query": "millet khichdi"})]
    reply = user.say("how fast can a millet khichdi come?", find, "It takes 99 minutes.")
    minutes = min(one["dish"]["eta_minutes"] for one in reply["dishes"])
    assert f"fastest about {minutes} minutes" in reply["text"] and "99" not in reply["text"]
    assert reply["dishes"][0]["dish"]["eta_minutes"] == minutes
