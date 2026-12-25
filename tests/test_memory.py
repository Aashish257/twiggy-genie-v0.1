"""Order memory: off until the user allows it, private, and gone when they say so."""

import pytest
from sqlalchemy import select, update

from app.models import Dish, Restaurant

pytestmark = pytest.mark.usefixtures("catalog")


def buy(user, *dishes):
    for dish_id, quantity in dishes:
        user.change(dish_id, quantity)
    preview = user.request("POST", "/api/orders/preview", {})
    body = {"confirmation_id": preview["confirmation_id"], "approvals": preview["approvals_needed"]}
    return user.request("POST", "/api/orders", body, 201)["order_id"]


def memory(user):
    return user.request("GET", "/api/memory")


def summary(user):
    return [
        ([(item["dish_id"], item["quantity"]) for item in order["items"]], order["times"])
        for order in memory(user)["orders"]
    ]


def test_it_is_off_until_the_user_switches_it_on(shopper):
    user = shopper()
    assert user.request("GET", "/api/profile")["remember_orders"] is False
    buy(user, ("D0001", 1))
    assert memory(user) == {"enabled": False, "orders": []}
    assert user.profile(remember_orders=True)["remember_orders"] is True
    assert summary(user) == [([("D0001", 1)], 1)]
    user.profile(remember_orders=False)
    assert memory(user) == {"enabled": False, "orders": []}


def test_the_most_ordered_comes_first_with_its_latest_quantity(shopper):
    user = shopper()
    user.profile(remember_orders=True)
    buy(user, ("D0002", 1))
    buy(user, ("D0002", 3))
    buy(user, ("D0001", 1), ("D0002", 1))
    assert summary(user) == [([("D0002", 3)], 2), ([("D0001", 1), ("D0002", 1)], 1)]
    first = memory(user)["orders"][0]
    assert first["restaurant_id"] == "R001" and first["restaurant_name"] == "Chaat Hub 1"


def test_cancelled_orders_and_other_cities_do_not_count(shopper):
    user = shopper()
    user.profile(remember_orders=True)
    order_id = buy(user, ("D0001", 1))
    user.request("POST", f"/api/orders/{order_id}/cancel")
    assert summary(user) == []
    buy(user, ("D0002", 1))
    user.profile(city="Pune")
    assert summary(user) == []


def test_forgetting_keeps_the_orders_themselves(shopper):
    user = shopper()
    user.profile(remember_orders=True)
    buy(user, ("D0001", 1))
    assert user.client.delete("/api/memory", headers=user.headers).status_code == 204
    assert memory(user) == {"enabled": True, "orders": []}
    assert len(user.request("GET", "/api/orders")["items"]) == 1
    # Switching it off and on does not bring anything back.
    user.profile(remember_orders=False)
    user.profile(remember_orders=True)
    assert summary(user) == []
    buy(user, ("D0002", 1))
    assert summary(user) == [([("D0002", 1)], 1)]


def test_it_belongs_to_one_user(shopper, client):
    mine, other = shopper(), shopper()
    for user in (mine, other):
        user.profile(remember_orders=True)
    buy(mine, ("D0001", 1))
    assert summary(other) == []
    assert client.get("/api/memory").status_code == client.delete("/api/memory").status_code == 401


def test_switching_it_leaves_a_waiting_order_and_the_diet_alone(shopper):
    user = shopper(diet="veg", allergens=["peanut"])
    before = user.request("GET", "/api/profile")
    user.change("D0001")
    preview = user.request("POST", "/api/orders/preview", {})
    after = user.profile(remember_orders=True)
    assert after == before | {"remember_orders": True}
    body = {"confirmation_id": preview["confirmation_id"], "approvals": []}
    user.request("POST", "/api/orders", body, 201)
    # Together with a real change of the profile, the preview is void as always.
    user.change("D0001")
    preview = user.request("POST", "/api/orders/preview", {})
    user.profile(remember_orders=False, allergens=["peanut", "soy"])
    refused = user.request(
        "POST", "/api/orders", {"confirmation_id": preview["confirmation_id"], "approvals": []}, 409
    )
    assert "confirmation_outdated" in refused["reasons"]


@pytest.mark.parametrize("value", ["yes", 1, None])
def test_permission_must_be_explicit(shopper, value):
    shopper().request("PATCH", "/api/profile", {"remember_orders": value}, 422)


def test_it_cannot_be_switched_on_by_the_official_token_request(client):
    body = {"diet": "veg", "city": "Pune", "allergens": [], "budget": 300, "remember_orders": True}
    token = client.post("/api/eval/token", json=body).json()["token"]
    profile = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"}).json()
    assert profile["remember_orders"] is False


def test_a_remembered_dish_is_still_checked(shopper, session):
    """The memory is only a suggestion: closed places and new allergies are refused as always."""
    user = shopper()
    user.profile(remember_orders=True)
    dish = session.scalar(
        select(Dish).where(Dish.restaurant_id == "R001", Dish.allergens != []).order_by(Dish.id)
    )
    buy(user, (dish.id, 1))
    user.profile(allergens=dish.allergens)
    assert summary(user) == [([(dish.id, 1)], 1)]
    assert "contains_allergen" in user.change(dish.id, status=409)["reasons"]
    user.profile(allergens=[])
    session.execute(update(Restaurant).where(Restaurant.id == "R001").values(is_open=False))
    session.expire_all()
    assert "restaurant_closed" in user.change(dish.id, status=409)["reasons"]
