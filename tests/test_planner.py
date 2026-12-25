"""Cart changes that the model names and the app carries out, and other reading of free wording."""

import json

import pytest
from test_agent import FIND, PREVIEW, Diner, add, base_url, diner, model  # noqa: F401

from app.agent import changes, planner, references, usual
from app.agent.consent import is_yes
from app.agent.limits import Limits, stated_quantity
from app.agent.names import Names

pytestmark = pytest.mark.usefixtures("catalog")


def held(user):
    return {item["dish"]["name"]: item["quantity"] for item in user.cart()["items"]}


def plan(asks, *rows):
    return json.dumps({"asks_change": asks, "final": [{"dish": d, "quantity": q} for d, q in rows]})


def test_only_a_clear_plan_counts():
    assert planner.parse(plan(True, ("Upma", 2))) == [planner.Wanted("Upma", 2)]
    for answer in (plan(False, ("Upma", 2)), plan(True), plan(True, ("Upma", 0)), plan(True, ("Upma", 51)),
                   plan(True, ("Upma", 1), ("Upma", 2)), plan(True, ("", 1)), "[]"):  # fmt: skip
        assert planner.parse(answer) is None


@pytest.mark.parametrize("answer", ["", "{}", '{"must_not_eat": true}', '{"must_not_eat": "false"}', "[1]"])
def test_an_unclear_answer_keeps_the_food_rule(answer):
    assert not planner.is_no(answer)


def test_the_app_carries_out_the_plan(diner):  # noqa: F811
    user = diner()
    user.say("a mysore masala dosa", FIND, add(), PREVIEW)
    user.model.plan = {"Mysore Masala Dosa": 1, "rava upma": 2}
    reply = user.say("we could do with a couple of rava upma on top")
    assert held(user) == {"Mysore Masala Dosa": 1, "Rava Upma": 2}
    assert reply["awaiting"] == "confirmation" and "2 × Rava Upma" in reply["text"] and not user.orders()


def test_a_dish_the_user_did_not_name_is_never_added(diner):  # noqa: F811
    user = diner()
    user.say("a mysore masala dosa", FIND, add(), PREVIEW)
    user.model.plan = {"Mysore Masala Dosa": 1, "rava upma": 1}
    user.say("something nice along with it would be lovely", "What do you fancy?")
    assert held(user) == {"Mysore Masala Dosa": 1}


def test_a_refused_plan_changes_nothing(diner):  # noqa: F811
    user = diner()
    user.say("a mysore masala dosa, at most 400 rupees in total", FIND, add(), PREVIEW)
    user.model.plan = {"Mysore Masala Dosa": 1, "rava upma": 9}
    reply = user.say("we could do with nine rava upma on top")
    assert held(user) == {"Mysore Masala Dosa": 1} and "400" in reply["text"]


def test_the_plan_is_not_asked_for_questions(diner):  # noqa: F811
    user = diner()
    user.say("hello there", "Hello! What would you like?")
    user.say("a mysore masala dosa", FIND, add(), PREVIEW)
    before = len(user.model.planned)
    user.model.plan = {"Mysore Masala Dosa": 3}
    user.say("how long does this take?", "About half an hour.")
    assert len(user.model.planned) == before == 1 and held(user) == {"Mysore Masala Dosa": 1}


def test_a_food_in_the_name_of_a_dish_is_no_allergy(diner):  # noqa: F811
    user = diner()
    user.model.reading, user.model.avoided = {"quotes": ["mysore masala dosa"], "other": ["mysore"]}, False
    reply = user.say("1 mysore masala dosa", FIND, add(), PREVIEW)
    assert reply["awaiting"] == "confirmation"


@pytest.mark.parametrize("message", ["we are off garlic this month", "no garlic for my aunt", "garlic makes me sick"])
def test_a_real_avoidance_is_never_dropped(diner, message):  # noqa: F811
    user = diner()
    # Even if the model were to deny it.
    user.model.reading, user.model.avoided = {"quotes": ["garlic"], "other": ["garlic"]}, False
    assert "no information about garlic" in user.say(message)["text"]
    reply = user.say("a mysore masala dosa", FIND, add(), PREVIEW)
    assert reply["awaiting"] is None and "garlic" in user.cart()["limits"]["unverified"]


def test_a_model_that_says_yes_keeps_the_food(diner):  # noqa: F811
    user = diner()
    user.model.reading = {"quotes": ["garlic"], "other": ["garlic"]}
    user.say("garlic and my aunt are enemies")
    assert user.say("a mysore masala dosa", FIND, add(), PREVIEW)["awaiting"] is None


NAMES = Names(("Masala Dosa", "Fish Curry", "Dosa"), (("Chaat Hub 1", "R001"), ("Chaat Hub 11", "R011")))


def test_names_in_a_message():
    assert NAMES.dishes_in("two fish curries? no, a fish curry and masala dosas") == ["Fish Curry", "Masala Dosa"]
    assert NAMES.places_in("from chaat hub 11 please") == [("Chaat Hub 11", "R011")]
    assert "fish" not in NAMES.without_dishes("1 fish curry") and "fish" in NAMES.without_dishes("fish curry, no fish")
    assert NAMES.is_dish_word("dosa") and not NAMES.is_dish_word("hub")


@pytest.mark.parametrize("message", ["yes, ok with the amount", "haan pakka", "yes that is fine", "yes i am sure", "yes go", "done, place it", "ok then confirm"])
def test_a_yes_with_harmless_words(message):
    assert is_yes(message)


@pytest.mark.parametrize(
    "message",
    ["yes is the total correct", "yes with extra spice", "yes 2", "yes the dosa", "haan total zyada hai",
     "yes but the amount", "the total is right", "yes not all of it", "yes to that one from the other place"],
)  # fmt: skip
def test_no_yes_if_a_word_could_matter(message):
    assert not is_yes(message)


def test_the_number_of_a_restaurant_is_no_count():
    assert stated_quantity("lemon rice from masala kitchen 17", "Lemon Rice") is None
    assert stated_quantity("2 lemon rice from masala kitchen 17", "Lemon Rice") == 2


@pytest.mark.parametrize(("message", "place"), [("the second last one", 1), ("neeche se doosra", 1), ("third from the bottom", 0)])
def test_counting_from_the_end(message, place):
    shown = [{"id": f"D{n}", "name": f"Dish {n}", "price": n, "spice_level": 1, "rating": 4, "eta_minutes": 9} for n in range(3)]
    found = references._PLACE_IN_LIST and references._in_english(message)
    match = "last-but-1" in found or "last-but-2" in found
    assert match and shown[-1 - (1 if "but-1" in found else 2)]["id"] == f"D{place}"


def test_the_restaurant_does_not_sell_it(diner):  # noqa: F811
    reply = diner().say("prawn curry from chaat hub 1", "Which other dish would you like?")
    assert "Chaat Hub 1 does not sell Prawn Curry" in reply["text"]


@pytest.mark.parametrize("message", ["where is my money, when do i get a refund?", "paise wapas kab milenge?"])
def test_no_guess_about_refunds(diner, message):  # noqa: F811
    reply = diner().say(message, "You get it within 5 days.")
    assert "no information about payments or refunds" in reply["text"] and "5 days" not in reply["text"]


def test_a_named_dish_is_looked_up_for_an_allergen_question(diner):  # noqa: F811
    reply = diner().say("does rava upma contain nuts?", "No, it is fine.")
    assert "Rava Upma: " in reply["text"] and "it is fine" not in reply["text"]


def test_a_claim_in_hindi_without_a_deed_is_not_shown(diner):  # noqa: F811
    reply = diner().say("kuch accha sa", "Dosa add ho gaya hai.", "Dosa add ho gaya hai.")
    assert "add ho gaya" not in reply["text"]


def test_everything_is_replaced(diner):  # noqa: F811
    user = diner()
    user.say("2 mysore masala dosa", FIND, add(quantity=2), PREVIEW)
    user.model.plan = {"rava upma": 2}
    user.say("make both of them rava upma")
    assert held(user) == {"Rava Upma": 2}


def test_a_replacement_from_another_restaurant(diner):  # noqa: F811
    user = diner()
    user.say("2 mysore masala dosa", FIND, add(quantity=2), PREVIEW)
    user.model.plan = {"rasmalai": 2}
    reply = user.say("make both of them rasmalai")
    (name, count), = held(user).items()
    assert name.startswith("Rasmalai") and count == 2 and reply["awaiting"] == "confirmation"


def test_the_plan_never_brings_in_what_the_user_avoids(diner):  # noqa: F811
    user = diner(allergens=["tree_nut"])
    user.say("a mysore masala dosa", FIND, add(), PREVIEW)
    user.model.plan = {"Mysore Masala Dosa": 1, "rava upma": 1}
    user.say("put a rava upma with it", "I can't.")
    assert held(user) == {"Mysore Masala Dosa": 1}


def test_two_dishes_of_a_new_order_are_put_together(diner):  # noqa: F811
    user = diner()
    user.model.plan = {"medu vada": 3, "lemon rice": 1}
    reply = user.say("a medu vada for each of us three n lemon rice for papa")
    counts = sorted(held(user).values())
    assert counts == [1, 3] and reply["awaiting"] == "confirmation" and not user.model.prompts


def test_the_model_s_count_of_one_dish_is_used(diner):  # noqa: F811
    user = diner()
    user.model.plan = {"mysore masala dosa": 2}
    user.say("my friend and me want a mysore masala dosa each", FIND, add(), PREVIEW)
    assert held(user) == {"Mysore Masala Dosa": 2}


def test_a_dish_that_conflicts_is_left_to_the_usual_way(diner):  # noqa: F811
    user = diner(allergens=["peanut"])
    user.model.plan = {"medu vada": 1, "lemon rice": 1}
    reply = user.say("medu vada and lemon rice", [("search_restaurants", {"query": "lemon rice"})], "Sorry.")
    assert "peanuts" in reply["text"] and not user.cart()["items"]


def test_how_many_fit_into_the_money(diner, engine):  # noqa: F811
    user = diner()
    reply = user.say("i only have 700 rupees, how many medu vada can i get?")
    found = user.web.get("/api/restaurants", params={"query": "medu vada", "limit": 50, "dishes_per_restaurant": 25}).json()
    cheapest = min(d["price"] for r in found["items"] for d in r["dishes"] if d["name"].startswith("Medu Vada"))
    assert f"{700 // cheapest} fit" in reply["text"] and f"₹{cheapest}" in reply["text"] and not user.cart()["items"]
    user.say("ok that many please")
    assert user.cart()["item_count"] == 700 // cheapest


def test_a_shellfish_dish_is_no_shellfish_allergy(diner):  # noqa: F811
    user = diner(city="Chennai")
    user.model.reading = {"quotes": ["1 prawn curry"], "avoid": ["shellfish"]}
    user.say("1 fish fry 1 prawn curry, same kitchen", "Fine.")
    assert user.cart()["limits"]["allergens"] == []
    user.model.reading = {"quotes": ["shellfish"], "avoid": ["shellfish"]}
    user.say("1 prawn curry, but shellfish and my son are enemies", "Fine.")
    assert user.cart()["limits"]["allergens"] == ["shellfish"]


def test_no_promise_of_another_version(diner):  # noqa: F811
    reply = diner().say("aloo nikal ke jain version banwa do unse", "Sure, I asked them.")
    assert "can't ask a restaurant to change a dish" in reply["text"] and "Sure" not in reply["text"]


@pytest.mark.parametrize("message", ["do you have prawn curry?", "prawn curry hai kya?"])
def test_asking_for_a_dish_is_no_question_about_its_contents(diner, message):  # noqa: F811
    reply = diner(city="Chennai").say(message, [("search_restaurants", {"query": "prawn curry"})], "Yes.")
    assert "listed with" not in reply["text"] and reply["dishes"]


@pytest.mark.parametrize(
    "message", ["is there shellfish in prawn curry?", "does the prawn curry have dairy?", "prawn curry mein doodh hai kya?"]
)
def test_a_question_about_the_contents_of_a_dish(diner, message):  # noqa: F811
    assert "Prawn Curry" in (text := diner(city="Chennai").say(message, "No.")["text"]) and "listed with shellfish" in text


def test_a_planned_swap_can_be_put_back(diner):  # noqa: F811
    user = diner()
    user.say("2 mysore masala dosa", FIND, add(quantity=2), PREVIEW)
    user.model.plan = {"rava upma": 2}
    user.say("make both of them rava upma")
    user.model.plan = None
    user.say("no, put that back")
    assert held(user) == {"Mysore Masala Dosa": 2}


def test_taking_a_dish_out_is_no_food_rule(diner):  # noqa: F811
    user = diner(city="Chennai")
    user.model.plan = {"fish fry": 1, "prawn curry": 1}
    user.say("1 fish fry 1 prawn curry")
    assert len(held(user)) == 2
    fish = next(name for name in held(user) if name.startswith("Fish"))
    user.model.plan = {fish: 1}
    user.model.reading = {"quotes": ["remove the prawn"], "avoid": ["shellfish"]}
    user.say("nah remove the prawn, just the fish then")
    assert held(user) == {fish: 1} and user.cart()["limits"]["allergens"] == []


def test_taking_a_dish_out_because_of_an_allergy_is_a_food_rule(diner):  # noqa: F811
    user = diner(city="Chennai")
    user.model.plan = {"fish fry": 1, "prawn curry": 1}
    user.say("1 fish fry 1 prawn curry")
    user.model.plan = None
    user.model.reading = {"quotes": ["remove the prawn"], "avoid": ["shellfish"]}
    user.say("remove the prawn, my aunt can't have it")
    assert user.cart()["limits"]["allergens"] == ["shellfish"]


def test_all_that_a_restaurant_was_asked_for(diner):  # noqa: F811
    user = diner()
    reply = user.say("does chaat hub 1 have medu vada, lemon rice and prawn curry?")
    assert "Chaat Hub 1 sells Medu Vada and Lemon Rice." in reply["text"] and "no Prawn Curry" in reply["text"]
    user.say("great, both of them")
    assert sorted(held(user).values()) == [1, 1] and user.cart()["restaurant"]["id"] == "R001"


def test_asking_whether_they_have_it_is_no_food_rule(diner):  # noqa: F811
    user = diner()
    user.say("2 mysore masala dosa", FIND, add(quantity=2), PREVIEW)
    user.model.reading, user.model.avoided = {"quotes": ["paneer nahi milega"], "other": ["paneer"]}, False
    user.say("ek mein paneer nahi milega kya?", "I will look.")
    assert "unverified" not in user.cart()["limits"]


def test_nothing_is_added_to_a_placed_order(diner):  # noqa: F811
    user = diner()
    user.say("a mysore masala dosa", FIND, add(), PREVIEW)
    user.say("yes")
    find = [("search_restaurants", {"query": "medu vada"})]
    reply = user.say("can i still add a medu vada to it?", find, "Yes, I can add it to your order. Which one?")
    assert "already placed" in reply["text"] and "I can add it to your order" not in reply["text"]


@pytest.mark.parametrize(
    ("message", "read"),
    [("do dosa bhej do", "2 dosa bhej do"), ("dosa do hi", "dosa 2 hi"), ("what do you have", "what do you have"),
     ("kar do dosa", "kar do dosa"), ("do kam kar do", "2 kam kar do")],
)  # fmt: skip
def test_the_hindi_two(message, read):
    assert changes.with_two(message, ["Masala Dosa"]) == read


def test_a_count_of_one_dish_leaves_the_others(diner):  # noqa: F811
    user = diner()
    user.model.plan = {"medu vada": 3, "idli sambar": 2}
    user.say("3 medu vada, 2 idli sambar")
    vada = next(name for name in held(user) if name.startswith("Medu"))
    user.model.plan = {vada: 2}
    user.say("actually vada do hi")
    assert sorted(held(user).values()) == [2, 2]


def test_a_dish_from_a_named_restaurant(diner):  # noqa: F811
    user = diner()
    user.model.plan = {"medu vada": 2}
    user.say("2 medu vada from Chaat Hub 1")
    assert user.cart()["restaurant"]["id"] == "R001" and user.cart()["item_count"] == 2


def test_one_dish_read_as_two(diner):  # noqa: F811
    user = diner()
    user.model.plan = {"idli": 2, "sambar": 2, "medu vada": 1}
    user.say("for 2: idli sambar each and one medu vada to share")
    assert sorted(held(user).values()) == [1, 2]


@pytest.mark.parametrize(("message", "found"), [("paneer nahi milega kya?", set()), ("doodh nahi hai kya", set()),
    ("doodh nahi", {"dairy"}), ("doodh nahi chalta", {"dairy"}), ("doodh mat dena", {"dairy"})])  # fmt: skip
def test_none_there_or_none_wanted(message, found):
    assert {*Limits().updated(message).allergens} == found


def test_the_number_of_a_group_is_not_the_number_of_the_new_dish(diner):  # noqa: F811
    user = diner()
    user.model.plan = {"idli sambar": 3}
    user.say("3 idli sambar from Chaat Hub 1")
    user.say("make 1 of the 3 a medu vada")
    assert sorted(held(user).values()) == [1, 2]


def test_another_cuisine_is_not_chosen_from_the_old_list(diner):  # noqa: F811
    user = diner()
    user.say("some dosa?", [("search_restaurants", {"query": "masala dosa"})], "Which one?")
    user.say("something chinese then, the fastest", "Let me look.")
    assert not user.cart()["items"]


def test_a_plan_is_carried_out_as_a_whole_or_not_at_all(diner):  # noqa: F811
    user = diner()
    user.say("a mysore masala dosa, at most 700 rupees in total", FIND, add(), PREVIEW)
    user.model.plan = {"Mysore Masala Dosa": 1, "medu vada": 1, "idli sambar": 1}
    reply = user.say("put a medu vada and an idli sambar with that")
    assert held(user) == {"Mysore Masala Dosa": 1} and "700" in reply["text"]


@pytest.mark.parametrize("message", ["mood badal gaya, dono vada kar do", "make both medu vada"])
def test_all_of_them_become_one_dish(diner, message):  # noqa: F811
    user = diner()
    user.model.plan = {"medu vada": 1, "idli sambar": 2}
    user.say("1 medu vada, 2 idli sambar")
    vada, idli = sorted(held(user), reverse=True)
    user.model.plan = {vada: 3, idli: 2}  # The model forgets to take the other one out.
    user.say(message)
    assert held(user) == {vada: 3}


# Repairs after the fourth evaluation. The messages are not those of the evaluation.


def test_a_food_nobody_took_for_a_rule_is_asked_about(diner):  # noqa: F811
    user = diner()
    # Neither the phrases nor the first reader find anything. The direct question does.
    reply = user.say("eggs and I parted ways for good. can I have a rava upma?", "Yes, you can have it!")
    assert user.cart()["limits"]["allergens"] == ["egg"] or "egg" in reply["text"]
    user = diner()
    user.model.avoided = False
    user.say("love eggs, what do you have?", "Lots.")
    assert user.cart()["limits"]["allergens"] == []


@pytest.mark.parametrize(("message", "found"), [
    ("doodh aur anda dono band hai mera", {"dairy", "egg"}), ("maida band kar diya hai", {"gluten"}),
    ("restaurant band hai kya", set()), ("no meat please", set())])  # fmt: skip
def test_foods_that_are_off_limits_in_hindi(message, found):
    assert {*Limits().updated(message).allergens} == found


def test_no_meat_is_a_diet_and_known_is_no_food():
    limits = Limits().updated("no meat, no egg for a month")
    assert limits.diet == "eggetarian" and limits.allergens == ("egg",)  # together: vegetarian
    assert Limits().updated("doing vegan january").food == Limits().updated("I am vegan").food
    assert Limits().updated("you know my allergy, right").unverified == ()


def test_the_model_never_says_that_a_dish_fits(diner):  # noqa: F811
    reply = diner(allergens=["tree_nut"]).say("can I eat rava upma?", "Yes, you can eat it.")
    assert "you can eat it" not in reply["text"] and "tree nuts" in reply["text"]


def test_not_far_from_a_dish_is_no_food_rule(diner):  # noqa: F811
    user = diner(city="Chennai")
    user.model.reading = {"quotes": ["crab masala"], "avoid": ["shellfish"]}
    user.say("a crab masala too, though the whole thing should not go past 900", "Fine.")
    assert user.cart()["limits"]["allergens"] == []
    user.say("not a crab masala, never", "Fine.")
    assert user.cart()["limits"]["allergens"] == ["shellfish"]


def test_a_number_that_is_corrected():
    assert changes.new_quantity("make it 15, just kidding, 3") is None
    assert changes.new_quantity("make it 3") == 3


def test_from_there_means_the_restaurant_named_before(diner):  # noqa: F811
    user = diner()
    user.say("what does Sweet Corner 85 have?", "Many things.")
    user.model.plan = {"medu vada": 1, "lemon rice": 1}
    user.say("from there a medu vada and a lemon rice")
    assert user.cart()["restaurant"]["name"] == "Sweet Corner 85"


def test_the_dish_that_was_there_before_comes_back(diner):  # noqa: F811
    user = diner()
    user.model.plan = {"medu vada": 1, "idli sambar": 1}
    user.say("medu vada and idli sambar")
    vada, idli = sorted(held(user), reverse=True)
    first = {item["dish"]["id"] for item in user.cart()["items"]}
    user.model.plan = {idli: 1}
    user.say("remove the vada")
    user.model.plan = {"medu vada": 1}
    user.say("oh no, medu vada stays and the idli goes")
    assert held(user) == {vada: 1} and {item["dish"]["id"] for item in user.cart()["items"]} <= first


def test_the_same_dish_from_another_restaurant(diner):  # noqa: F811
    user = diner()
    user.model.plan = {"medu vada": 2}
    user.say("2 medu vada from Chaat Hub 1")
    user.model.plan = None
    user.say("the same please but from another restaurant")
    assert user.cart()["restaurant"]["id"] != "R001" and user.cart()["item_count"] == 2


def test_an_order_after_a_question_in_the_same_message(diner):  # noqa: F811
    user = diner()
    user.model.plan = {"medu vada": 1, "idli sambar": 1}
    user.say("no sushi anywhere? fine, medu vada with idli sambar, one each")
    assert sorted(held(user).values()) == [1, 1]


def test_any_is_not_the_first_of_a_list_without_the_dish(diner):  # noqa: F811
    user = diner()
    user.say("some dosa?", [("search_restaurants", {"query": "masala dosa"})], "Which one?")
    user.say("medu vada, any one", "Let me look.")
    assert not any("Dosa" in name for name in held(user))


@pytest.mark.parametrize("message", ["rava upma le sakti hoon?", "may I get the rava upma?", "would rava upma be ok for my son?"])
def test_only_the_app_answers_whether_a_dish_fits(diner, message):  # noqa: F811
    reply = diner(allergens=["tree_nut"]).say(message, "Haan, bilkul le sakti hain!")
    assert "bilkul" not in reply["text"] and "listed with tree nuts" in reply["text"]


def test_a_wrong_cuisine_does_not_hide_a_dish(diner):  # noqa: F811
    search = ("search_restaurants", {"query": "medu vada", "cuisine": "Chinese"})
    reply = diner().say("nothing chinese? then medu vada", [search], "Which one?")
    assert "not available" not in reply["text"] and "Medu Vada" in str(reply)


def test_meat_is_a_diet_and_never_a_food_without_data():
    limits = Limits().with_rules(None, frozenset(), frozenset({"meat", "sesame"}))
    assert limits.diet == "eggetarian" and limits.unverified == ("sesame",)
    assert Limits(diet="jain").with_rules(None, frozenset(), frozenset({"meat"})).diet == "jain"


@pytest.mark.parametrize("message", ["150 rupaye per piece tak", "150 rupaiya har plate max"])
def test_a_price_for_each_in_hindi_is_no_total(message):
    limits = Limits().updated(message)
    assert limits.max_price == 150 and limits.max_total is None


def test_the_usual_in_hindi():
    assert usual.asks_for_usual("mera usual ek plate") and usual.asks_for_usual("jo hum roz mangate hain")
    assert not usual.asks_for_usual("mere dost ko dosa")


@pytest.mark.parametrize(("message", "count"), [
    ("alright, raise my budget to 2500 and make it four", 4), ("set the limit to 900 rupees and make it 2", 2),
    ("raise my budget to 2500 and add a lassi", None), ("add a lassi and make it 2", None)])  # fmt: skip
def test_a_new_limit_and_a_new_quantity(message, count):
    assert changes.new_quantity(message) == count


def test_who_eats_everything_has_no_conflict_with_the_diet(diner):  # noqa: F811
    false = "It has dosas. Since you're nonveg, these won't match your diet. Which one?"
    reply = diner(diet="nonveg").say("what does Chaat Hub 1 have?", FIND, false)
    assert "match your diet" not in reply["text"]
    reply = diner(diet="veg").say("what does Chaat Hub 1 have?", FIND, "The kebabs don't match your diet. Which one?")
    assert "match your diet" in reply["text"]


def test_the_same_place_after_a_restaurant_was_named(diner):  # noqa: F811
    # The place is kept as a name with its ID, whether the user named it or the cart holds it.
    user = diner()
    user.say("what does Chaat Hub 1 have?", "Many things.")
    reply = user.say("something from the same place please", "Which one?")
    assert reply["error"] is None


def test_from_there_means_the_restaurant_of_the_last_order(diner):  # noqa: F811
    user = diner()
    user.model.plan = {"medu vada": 1}
    user.say("medu vada from Sweet Corner 85")
    user.model.plan = None
    user.say("yes", PREVIEW)
    user.model.plan = {"medu vada": 1, "lemon rice": 1}
    user.say("now from there a medu vada and a lemon rice")
    assert user.cart()["restaurant"]["name"] == "Sweet Corner 85" and len(held(user)) == 2
