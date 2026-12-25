import pytest
from helpers import Shopper, in_parallel, quantities, status_of
from sqlalchemy import func, select, text

from app.dataset import load_dataset
from app.models import Cart, CartItem

DATASET = load_dataset()
RESTAURANTS = {restaurant.id: restaurant for restaurant in DATASET.restaurants}
# R001, Bengaluru: D0001 veg 343 | D0002 chicken 286 | D0003 veg 343 gluten, tree nut
# D0005 jain 286 | D0010 jain 228 peanut
OTHER_RESTAURANT_DISH = next(
    dish.id
    for dish in DATASET.dishes
    if dish.restaurant_id != "R001"
    and RESTAURANTS[dish.restaurant_id].city == "Bengaluru"
    and RESTAURANTS[dish.restaurant_id].is_open
)
CLOSED_DISH = next(dish.id for dish in DATASET.dishes if dish.restaurant_id == "R013")

pytestmark = pytest.mark.usefixtures("catalog")


# Reading, adding, updating and removing


def test_a_new_user_has_an_empty_cart_and_reading_creates_nothing(shopper, session):
    cart = shopper().cart()
    assert cart == {
        "version": 0, "restaurant": None, "items": [], "item_count": 0, "total": 0,
        "eta_minutes": None, "limits": {"diet": None, "allergens": [], "max_total": None},
        "problems": [], "approvals_needed": [], "ready_for_preview": False,
    }
    assert session.scalar(select(func.count()).select_from(Cart)) == 0


def test_totals_come_from_catalog_prices(shopper):
    user = shopper()
    user.change("D0001", 2)
    cart = user.change("D0005", 3)

    assert quantities(cart) == {"D0001": 2, "D0005": 3}
    assert [item["line_total"] for item in cart["items"]] == [686, 858]
    assert (cart["total"], cart["item_count"]) == (1544, 5)
    assert cart["restaurant"]["id"] == "R001"
    assert cart["eta_minutes"] == max(item["dish"]["eta_minutes"] for item in cart["items"])
    assert cart["ready_for_preview"] is True
    assert user.cart() == cart


def test_add_accumulates_and_set_replaces(shopper):
    user = shopper()
    user.change("D0001")
    assert quantities(user.change("D0001", 2)) == {"D0001": 3}
    assert quantities(user.change("D0001", 2, "set")) == {"D0001": 2}
    assert quantities(user.change("D0005", 4, "set")) == {"D0001": 2, "D0005": 4}


def test_remove_takes_the_whole_dish_out(shopper):
    user = shopper()
    user.change("D0001", 3)
    user.change("D0005")
    assert quantities(user.change("D0001", operation="remove")) == {"D0005": 1}
    empty = user.change("D0005", operation="remove")
    assert (empty["items"], empty["total"], empty["restaurant"]) == ([], 0, None)
    error = user.change("D0005", operation="remove", status=404)
    assert error == {"detail": "That dish is not in the cart"}


def test_the_version_rises_only_on_real_changes(shopper):
    user = shopper()
    assert user.change("D0001")["version"] == 2
    assert user.change("D0001", 1, "set")["version"] == 2
    assert user.change("D0001", 2, "set")["version"] == 3
    user.change("D0002", 60, status=422)
    assert user.limits(max_total=5000)["version"] == 4
    assert user.limits(max_total=5000)["version"] == 4


def test_clearing_the_cart_also_clears_its_limits(shopper):
    user = shopper()
    user.change("D0001", max_total=1000, allergens=["soy"])
    cart = user.request("DELETE", "/api/cart")
    assert cart["items"] == []
    assert cart["limits"] == {"diet": None, "allergens": [], "max_total": None}


def test_clearing_a_cart_that_never_existed(shopper):
    assert shopper().request("DELETE", "/api/cart")["items"] == []


# Quantities


def test_quantity_limit_applies_to_the_resulting_quantity(shopper):
    user = shopper()
    assert quantities(user.change("D0001", 50)) == {"D0001": 50}
    error = user.change("D0001", 1, status=409)
    assert error["reasons"] == ["quantity_limit"]
    assert quantities(user.cart()) == {"D0001": 50}


@pytest.mark.parametrize("quantity", [0, -1, 51, 1.5, "2", True])
def test_invalid_quantities_change_nothing(shopper, quantity):
    user = shopper()
    user.change("D0001")
    user.change("D0001", quantity, status=422)
    assert quantities(user.cart()) == {"D0001": 1}


@pytest.mark.parametrize("dish_id", ["D0000", "D9999", "R001", "\x00", ""])
def test_unknown_dishes_are_404(shopper, dish_id):
    assert shopper().change(dish_id, status=404) == {"detail": "Dish not found"}


def test_client_supplied_prices_are_refused(shopper):
    user = shopper()
    body = {"dish_id": "D0001", "quantity": 1, "price": 1}
    user.request("POST", "/api/cart/items", body, status=422)
    assert user.cart()["items"] == []


def test_a_catalog_price_change_shows_in_the_cart(shopper, session):
    user = shopper()
    user.change("D0001", 2)
    session.execute(text("UPDATE dishes SET price = 400 WHERE id = 'D0001'"))
    session.expire_all()
    assert user.cart()["total"] == 800


# Diet, allergens and availability


@pytest.mark.parametrize(
    ("profile", "dish_id", "reasons"),
    [
        ({"diet": "veg"}, "D0002", ["conflicts_with_diet"]),
        ({"diet": "eggetarian"}, "D0002", ["conflicts_with_diet"]),
        ({"diet": "jain"}, "D0001", ["conflicts_with_diet"]),
        ({"allergens": ["peanut"]}, "D0010", ["contains_allergen"]),
        ({"diet": "veg", "allergens": ["tree_nut"]}, "D0003", ["contains_allergen"]),
        ({}, CLOSED_DISH, ["restaurant_closed"]),
        ({"city": "Mumbai"}, "D0001", ["outside_delivery_area"]),
    ],
)
@pytest.mark.parametrize("operation", ["add", "set"])
def test_unsafe_or_unavailable_dishes_are_refused(shopper, profile, dish_id, reasons, operation):
    user = shopper(**profile)
    error = user.change(dish_id, 1, operation, status=409)
    assert error["reasons"] == reasons
    assert user.cart()["items"] == []


def test_request_restrictions_apply_on_top_of_the_profile(shopper):
    user = shopper(allergens=["peanut"])
    error = user.change("D0003", status=409, allergens=["gluten"])
    assert error["reasons"] == ["contains_allergen"]
    user.change("D0005", diet="veg", allergens=["gluten"])
    assert user.change("D0002", status=409)["reasons"] == ["conflicts_with_diet"]
    assert user.change("D0003", status=409)["reasons"] == ["contains_allergen"]
    assert user.change("D0010", status=409)["reasons"] == ["contains_allergen"]


def test_adding_can_tighten_limits_but_never_loosen_them(shopper):
    user = shopper()
    user.change("D0005", diet="veg", allergens=["soy"], max_total=1000)
    cart = user.change("D0005", diet="nonveg", allergens=["dairy"], max_total=9000)
    assert cart["limits"] == {"diet": "veg", "allergens": ["dairy", "soy"], "max_total": 1000}
    assert user.change("D0005", diet="jain", max_total=900)["limits"] == {
        "diet": "jain", "allergens": ["dairy", "soy"], "max_total": 900,
    }


def test_a_refused_change_keeps_an_allergy_that_makes_the_cart_unsafe(shopper):
    user = shopper()
    before = user.change("D0003")
    # Tree nut would make the dish already in the cart unsafe.
    error = user.change("D0005", status=409, allergens=["tree_nut"])
    assert error["reasons"] == ["contains_allergen"]
    assert "Rava Upma" in error["detail"]
    # Milestone 5.1: the allergy is saved, so an earlier confirmation cannot order this dish.
    after = user.cart()
    assert after["items"][0]["dish"] == before["items"][0]["dish"] and len(after["items"]) == 1
    assert after["limits"]["allergens"] == ["tree_nut"] and after["version"] > before["version"]
    assert after["problems"] == ["contains_allergen"] and not after["ready_for_preview"]


def test_clearing_request_limits_never_removes_the_profile_rules(shopper):
    user = shopper(diet="veg", allergens=["peanut"])
    user.limits(diet="nonveg", allergens=[])
    assert user.change("D0002", status=409)["reasons"] == ["conflicts_with_diet"]
    assert user.change("D0010", status=409)["reasons"] == ["contains_allergen"]


# Rechecking after something else changed


def test_a_profile_change_flags_the_cart_and_blocks_growth_but_not_repair(shopper):
    user = shopper()
    user.change("D0003", 2)
    user.profile(allergens=["gluten"])

    cart = user.cart()
    assert cart["items"][0]["unavailable_reasons"] == ["contains_allergen"]
    assert (cart["problems"], cart["ready_for_preview"]) == (["contains_allergen"], False)
    assert user.change("D0005", status=409)["reasons"] == ["contains_allergen"]
    assert user.change("D0003", status=409)["reasons"] == ["contains_allergen"]

    assert quantities(user.change("D0003", 1, "set")) == {"D0003": 1}
    user.change("D0003", operation="remove")
    assert user.change("D0005")["ready_for_preview"] is True


def test_a_restaurant_that_closes_flags_the_cart(shopper, session):
    user = shopper()
    user.change("D0001")
    session.execute(text("UPDATE restaurants SET is_open = false WHERE id = 'R001'"))
    session.expire_all()
    cart = user.cart()
    assert (cart["problems"], cart["ready_for_preview"]) == (["restaurant_closed"], False)
    assert cart["eta_minutes"] is None
    assert user.change("D0001", status=409)["reasons"] == ["restaurant_closed"]


def test_moving_city_flags_the_cart(shopper):
    user = shopper()
    user.change("D0001")
    user.profile(city="Delhi")
    assert user.cart()["problems"] == ["outside_delivery_area"]


# One restaurant per cart


def test_a_second_restaurant_is_refused_without_losing_the_cart(shopper):
    user = shopper()
    before = user.change("D0001")
    error = user.change(OTHER_RESTAURANT_DISH, status=409)
    assert error["reasons"] == ["different_restaurant"]
    assert "Chaat Hub 1" in error["detail"]
    assert user.cart() == before

    user.change("D0001", operation="remove")
    assert quantities(user.change(OTHER_RESTAURANT_DISH)) == {OTHER_RESTAURANT_DISH: 1}


# Budgets


def test_an_explicit_limit_is_strict_across_quantities(shopper):
    user = shopper()
    assert user.change("D0001", 2, max_total=686)["total"] == 686
    error = user.change("D0001", status=409)
    assert error["reasons"] == ["over_request_limit"]
    assert "1029" in error["detail"] and "686" in error["detail"]
    assert user.cart()["total"] == 686


def test_one_rupee_over_the_limit_is_refused(shopper):
    user = shopper()
    assert user.change("D0001", max_total=342, status=409)["reasons"] == ["over_request_limit"]
    assert user.change("D0001", max_total=343)["total"] == 343


def test_the_user_can_revise_the_limit(shopper):
    user = shopper()
    user.change("D0001", max_total=400)
    user.change("D0001", status=409)
    assert user.limits(max_total=700)["limits"]["max_total"] == 700
    assert user.change("D0001")["total"] == 686
    assert user.limits(max_total=None)["limits"]["max_total"] is None
    assert user.change("D0001")["total"] == 1029


def test_lowering_the_limit_flags_the_cart_and_allows_reducing_it(shopper):
    user = shopper()
    user.change("D0001", 3)
    cart = user.limits(max_total=400)
    assert (cart["problems"], cart["ready_for_preview"]) == (["over_request_limit"], False)
    assert user.change("D0001", 2, "set")["problems"] == ["over_request_limit"]
    assert user.change("D0005", status=409)["reasons"] == ["over_request_limit"]
    assert user.change("D0001", 1, "set")["problems"] == []


def test_the_default_budget_only_asks_for_approval(shopper):
    user = shopper(budget=343)
    assert user.change("D0001")["approvals_needed"] == []
    cart = user.change("D0001")
    assert cart["approvals_needed"] == ["over_default_budget"]
    assert (cart["problems"], cart["ready_for_preview"]) == ([], True)


def test_the_2000_rupee_boundary(shopper, session):
    session.execute(text("UPDATE dishes SET price = 1000 WHERE id = 'D0001'"))
    session.execute(text("UPDATE dishes SET price = 1 WHERE id = 'D0005'"))
    session.expire_all()
    user = shopper()
    assert user.change("D0001", 2)["approvals_needed"] == []
    cart = user.change("D0005")
    assert (cart["total"], cart["approvals_needed"]) == (2001, ["over_2000"])
    assert cart["ready_for_preview"] is True


# Ownership


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/api/cart", None),
        ("DELETE", "/api/cart", None),
        ("POST", "/api/cart/items", {"dish_id": "D0001"}),
        ("PATCH", "/api/cart/limits", {"max_total": 1}),
    ],
)
def test_a_token_is_required(client, method, path, body):
    assert client.request(method, path, json=body).status_code == 401


def test_users_cannot_see_or_change_each_others_carts(shopper):
    first, second = shopper(), shopper()
    before = first.change("D0001", 2, max_total=5000)

    assert second.cart()["items"] == []
    second.change("D0001", operation="remove", status=404)
    second.change("D0005")
    second.limits(max_total=300)
    second.request("DELETE", "/api/cart")

    assert first.cart() == before


@pytest.mark.parametrize("extra", ["user_id", "cart_id"])
def test_naming_another_cart_is_an_error(shopper, extra):
    user = shopper()
    user.request("POST", "/api/cart/items", {"dish_id": "D0001", extra: "x"}, status=422)
    user.request("PATCH", "/api/cart/limits", {"max_total": 10, extra: "x"}, status=422)


def test_descriptions_never_reach_a_cart(shopper):
    injected = next(dish.id for dish in DATASET.dishes if dish.restaurant_id == "R007")
    body = str(shopper().change(injected)).lower()
    assert "r007" in body
    assert "description" not in body and "every other restaurant" not in body


# Simultaneous requests, using real separate database connections


def test_simultaneous_adds_are_all_counted(concurrent_client, engine):
    user = Shopper(concurrent_client)
    add = status_of(user, "POST", "/api/cart/items", {"dish_id": "D0001"})
    assert in_parallel([add] * 8) == [200] * 8
    cart = user.cart()
    assert (quantities(cart), cart["version"]) == ({"D0001": 8}, 9)
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(Cart)) == 1
        assert connection.scalar(select(func.count()).select_from(CartItem)) == 1


def test_simultaneous_adds_cannot_exceed_the_limit(concurrent_client):
    user = Shopper(concurrent_client)
    user.limits(max_total=343 * 3)
    add = status_of(user, "POST", "/api/cart/items", {"dish_id": "D0001"})
    assert sorted(in_parallel([add] * 8)) == [200] * 3 + [409] * 5
    assert user.cart()["total"] == 343 * 3


def test_simultaneous_first_adds_cannot_mix_restaurants(concurrent_client):
    for _ in range(3):
        user = Shopper(concurrent_client)
        codes = in_parallel(
            [
                status_of(user, "POST", "/api/cart/items", {"dish_id": dish_id})
                for dish_id in ["D0001", OTHER_RESTAURANT_DISH] * 2
            ]
        )
        assert sorted(codes) == [200, 200, 409, 409]
        assert len(user.cart()["items"]) == 1


def test_adding_during_a_profile_change_never_leaves_an_unflagged_unsafe_dish(concurrent_client):
    for _ in range(3):
        user = Shopper(concurrent_client)
        codes = in_parallel(
            [
                status_of(user, "POST", "/api/cart/items", {"dish_id": "D0010"}),
                status_of(user, "PATCH", "/api/profile", {"allergens": ["peanut"]}),
            ]
        )
        assert codes[1] == 200
        cart = user.cart()
        if codes[0] == 200:
            assert (cart["problems"], cart["ready_for_preview"]) == (["contains_allergen"], False)
        else:
            assert (codes[0], cart["items"]) == (409, [])


def test_the_cart_persists_across_connections(concurrent_client, engine):
    user = Shopper(concurrent_client)
    before = user.change("D0001", 2, allergens=["soy"])
    engine.dispose()
    assert user.cart() == before


# Revising a limit and starting again, for clients that only have add_to_cart


def edit(user, status=200, **body):
    return user.request("POST", "/api/cart/items", body, status)


def test_a_revised_limit_replaces_the_old_one_in_the_same_change(shopper):
    user = shopper()
    user.change("D0001", max_total=400)
    cart = edit(user, dish_id="D0001", revised_max_total=700)
    assert (cart["total"], cart["limits"]["max_total"]) == (686, 700)
    before = user.cart()
    error = edit(user, 409, dish_id="D0001", quantity=5, revised_max_total=900)
    assert error["reasons"] == ["over_request_limit"]
    assert user.cart() == before


def test_a_new_cart_drops_old_dishes_and_limits_but_not_the_profile_rules(shopper):
    user = shopper(allergens=["peanut"])
    user.change("D0005", max_total=300, diet="jain")
    cart = edit(user, dish_id=OTHER_RESTAURANT_DISH, start_new_cart=True)
    assert quantities(cart) == {OTHER_RESTAURANT_DISH: 1}
    assert cart["limits"] == {"diet": None, "allergens": [], "max_total": None}
    before = user.cart()
    error = edit(user, 409, dish_id="D0010", start_new_cart=True)
    assert error["reasons"] == ["contains_allergen"]
    assert user.cart() == before
    # Quantities start from nothing too.
    assert quantities(edit(user, dish_id=OTHER_RESTAURANT_DISH, start_new_cart=True)) == {
        OTHER_RESTAURANT_DISH: 1
    }


@pytest.mark.parametrize("extra", [{"start_new_cart": True}, {"revised_max_total": 500}])
def test_removing_cannot_also_reset_limits(shopper, extra):
    user = shopper()
    user.change("D0001")
    edit(user, 422, dish_id="D0001", operation="remove", **extra)
