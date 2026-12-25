import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from helpers import Shopper, in_parallel, quantities, status_of
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from app.main import app
from app.models import Confirmation, Order, OrderEvent
from app.services import orders

# R001, Bengaluru: D0001 veg 343 | D0005 jain 286 | D0010 jain 228 peanut
pytestmark = pytest.mark.usefixtures("catalog")


def preview(user, status=200, **body):
    return user.request("POST", "/api/orders/preview", body, status)


def place(user, confirmation_id, status=201, **body):
    return user.request("POST", "/api/orders", {"confirmation_id": confirmation_id} | body, status)


def order_for(user, dish_id="D0001", quantity=1):
    user.change(dish_id, quantity)
    return place(user, preview(user)["confirmation_id"])


def count(session, model=Order):
    return session.scalar(select(func.count()).select_from(model))


def run_sql(session, statement, **values):
    session.execute(text(statement), values)
    session.commit()
    session.expire_all()


def age_order(session, order_id, seconds):
    """Move an order into the past, as if the time had gone by."""
    for table, column in (("orders", "placed_at"), ("order_events", "occurred_at")):
        key = "id" if table == "orders" else "order_id"
        run_sql(
            session,
            f"UPDATE {table} SET {column} = {column} - make_interval(secs => :seconds) "
            f"WHERE {key} = :order_id",
            seconds=seconds,
            order_id=order_id,
        )


# Preview


def test_preview_shows_the_full_price_breakdown_and_places_nothing(shopper, session):
    user = shopper(budget=5000)
    user.change("D0001", 2)
    user.change("D0005", 3)
    before = datetime.now(UTC)
    body = preview(user)

    assert [
        (i["dish"]["id"], i["dish"]["price"], i["quantity"], i["line_total"]) for i in body["items"]
    ] == [("D0001", 343, 2, 686), ("D0005", 286, 3, 858)]
    assert body["total"] == 1544
    assert body["restaurant"]["id"] == "R001"
    assert body["eta_minutes"] > 0
    assert (body["delivery_city"], body["delivery_address"]) == ("Bengaluru", None)
    assert body["approvals_needed"] == []
    lifetime = datetime.fromisoformat(body["expires_at"]) - before
    assert timedelta(seconds=299) < lifetime < timedelta(seconds=302)
    assert count(session) == 0
    assert quantities(user.cart()) == {"D0001": 2, "D0005": 3}


def test_only_a_hash_of_the_confirmation_is_stored(shopper, session):
    user = shopper()
    user.change("D0001")
    token = preview(user)["confirmation_id"]
    stored = session.scalars(select(Confirmation)).one()
    assert len(token) >= 43
    assert token not in (stored.token_hash, str(stored.id), stored.content_digest)
    place(user, stored.token_hash, status=409)
    place(user, str(stored.id), status=409)


def test_an_empty_cart_cannot_be_previewed(shopper):
    assert preview(shopper(), status=409)["reasons"] == ["empty_cart"]


def test_a_cart_with_problems_cannot_be_previewed(shopper):
    user = shopper()
    user.change("D0010")
    user.profile(allergens=["peanut"])
    assert preview(user, status=409)["reasons"] == ["contains_allergen"]


def test_preview_enforces_a_stated_limit(shopper, session):
    user = shopper()
    user.change("D0001", 2)
    assert preview(user, status=409, max_total=685)["reasons"] == ["over_request_limit"]
    assert user.cart()["limits"]["max_total"] is None
    token = preview(user, max_total=686)["confirmation_id"]
    # The limit now belongs to the cart, and a later preview cannot raise it.
    assert user.cart()["limits"]["max_total"] == 686
    preview(user, max_total=9000)
    assert user.cart()["limits"]["max_total"] == 686
    place(user, token)


# Placement


def test_placing_creates_the_order_and_clears_the_cart(shopper):
    user = shopper()
    user.profile(address="12 MG Road", lat=13.0, lng=77.6)
    user.change("D0001", 2, max_total=2000, allergens=["soy"])
    order = place(user, preview(user)["confirmation_id"])

    assert order["status"] == "PLACED"
    assert order["items"] == [
        {"dish_id": "D0001", "name": "Mysore Masala Dosa", "unit_price": 343, "quantity": 2,
         "line_total": 686}
    ]
    assert (order["total"], order["restaurant_id"]) == (686, "R001")
    assert (order["delivery_address"], order["delivery_city"]) == ("12 MG Road", "Bengaluru")
    assert [event["status"] for event in order["history"]] == ["PLACED"]
    assert order["can_cancel"] is True

    cart = user.cart()
    assert (cart["items"], cart["total"]) == ([], 0)
    assert cart["limits"] == {"diet": None, "allergens": [], "max_total": None}
    assert user.request("GET", f"/api/orders/{order['id']}") == order


def test_past_orders_keep_their_prices(shopper, session):
    user = shopper()
    order = order_for(user)
    run_sql(session, "UPDATE dishes SET price = 999, name = 'Renamed' WHERE id = 'D0001'")
    assert user.request("GET", f"/api/orders/{order['id']}")["items"] == order["items"]


@pytest.mark.parametrize("token", ["yes", "confirmed", "0" * 43, "' OR 1=1 --", str(uuid.uuid4())])
def test_forged_confirmations_are_refused(shopper, session, token):
    user = shopper()
    user.change("D0001")
    preview(user)
    assert place(user, token, status=409)["reasons"] == ["confirmation_invalid"]
    assert count(session) == 0


def test_an_order_needs_a_confirmation(shopper, session):
    user = shopper()
    user.change("D0001")
    user.request("POST", "/api/orders", {}, status=422)
    user.request("POST", "/api/orders", {"approvals": ["over_2000"]}, status=422)
    assert count(session) == 0


def test_another_users_confirmation_looks_the_same_as_a_forged_one(shopper, session):
    owner, thief = shopper(), shopper()
    for user in (owner, thief):
        user.change("D0001")
    token = preview(owner)["confirmation_id"]
    assert place(thief, token, status=409) == place(thief, "forged", status=409)
    assert count(session) == 0
    place(owner, token)


@pytest.mark.parametrize(("seconds_left", "status"), [(-1, 409), (0, 409), (30, 201)])
def test_expiry(shopper, session, seconds_left, status):
    user = shopper()
    user.change("D0001")
    token = preview(user)["confirmation_id"]
    run_sql(
        session,
        "UPDATE confirmations SET expires_at = :expiry",
        expiry=datetime.now(UTC) + timedelta(seconds=seconds_left),
    )
    body = place(user, token, status=status)
    if status == 409:
        assert body["reasons"] == ["confirmation_expired"]
        assert count(session) == 0
        place(user, preview(user)["confirmation_id"])


def test_reuse_is_refused_and_names_the_original_order(shopper, session):
    user = shopper()
    user.change("D0001")
    token = preview(user)["confirmation_id"]
    order = place(user, token)

    for _ in range(2):
        again = place(user, token, status=409)
        assert (again["reasons"], again["order_id"]) == (["confirmation_used"], order["id"])
    # Refilling the cart in the same way does not bring it back to life.
    user.change("D0001")
    assert place(user, token, status=409)["reasons"] == ["confirmation_used"]
    # Nor does its expiry hide what happened.
    run_sql(session, "UPDATE confirmations SET expires_at = now() - interval '1 day'")
    assert place(user, token, status=409)["order_id"] == order["id"]
    assert count(session) == 1


def test_a_second_preview_of_an_ordered_cart_is_dead(shopper, session):
    user = shopper()
    user.change("D0001")
    first, second = preview(user)["confirmation_id"], preview(user)["confirmation_id"]
    place(user, first)
    assert place(user, second, status=409)["reasons"] == ["confirmation_outdated"]
    assert count(session) == 1


# Changes between preview and placement


@pytest.mark.parametrize(
    ("change", "reasons"),
    [
        (lambda user, _: user.change("D0001"), ["confirmation_outdated"]),
        (lambda user, _: user.change("D0005"), ["confirmation_outdated"]),
        (lambda user, _: user.change("D0001", operation="remove"), ["confirmation_outdated"]),
        (lambda user, _: user.request("DELETE", "/api/cart"), ["confirmation_outdated"]),
        (lambda user, _: user.limits(max_total=5000), ["confirmation_outdated"]),
        (lambda user, _: user.limits(max_total=100), ["over_request_limit", "confirmation_outdated"]),
        (lambda user, _: user.profile(address="Somewhere new"), ["confirmation_outdated"]),
        (lambda user, _: user.profile(default_budget=10), ["confirmation_outdated"]),
        (lambda user, _: user.profile(diet="jain"), ["conflicts_with_diet", "confirmation_outdated"]),
        (
            lambda user, _: user.profile(city="Delhi"),
            ["outside_delivery_area", "confirmation_outdated"],
        ),
        (
            lambda _, session: run_sql(session, "UPDATE dishes SET price = 344 WHERE id = 'D0001'"),
            ["confirmation_outdated"],
        ),
        (
            lambda _, session: run_sql(session, "UPDATE dishes SET price = 342 WHERE id = 'D0001'"),
            ["confirmation_outdated"],
        ),
        (
            lambda _, session: run_sql(
                session, "UPDATE restaurants SET is_open = false WHERE id = 'R001'"
            ),
            ["restaurant_closed"],
        ),
    ],
    ids=["more", "other-dish", "removed", "cleared", "limit-raised", "limit-lowered", "address",
         "budget", "diet", "city", "price-up", "price-down", "closed"],
)
def test_any_relevant_change_blocks_the_old_confirmation(shopper, session, change, reasons):
    user = shopper()
    user.change("D0001")
    token = preview(user)["confirmation_id"]
    change(user, session)
    assert place(user, token, status=409)["reasons"] == reasons
    assert count(session) == 0


def test_allergens_are_checked_again_against_the_catalog(shopper, session):
    user = shopper(allergens=["soy"])
    user.change("D0001")
    token = preview(user)["confirmation_id"]
    run_sql(session, "UPDATE dishes SET allergens = '{soy}' WHERE id = 'D0001'")
    assert place(user, token, status=409)["reasons"] == ["contains_allergen"]
    assert count(session) == 0


def test_changing_and_changing_back_still_needs_a_new_preview(shopper):
    user = shopper()
    user.change("D0001")
    token = preview(user)["confirmation_id"]
    user.change("D0001", 2, "set")
    user.change("D0001", 1, "set")
    assert place(user, token, status=409)["reasons"] == ["confirmation_outdated"]


# Budget approval


def test_the_default_budget_needs_approval_only_when_exceeded(shopper, session):
    user = shopper(budget=343)
    order_for(user)
    user.change("D0001", 2)
    body = preview(user)
    assert body["approvals_needed"] == ["over_default_budget"]
    error = place(user, body["confirmation_id"], status=409)
    assert (error["reasons"], error["approvals_needed"]) == (
        ["approval_required"], ["over_default_budget"],
    )
    assert count(session) == 1
    # The confirmation survives, so the user can be asked and then approve.
    place(user, body["confirmation_id"], approvals=["over_default_budget"])


def test_the_2000_rupee_rule(shopper, session):
    run_sql(session, "UPDATE dishes SET price = 1000 WHERE id = 'D0001'")
    run_sql(session, "UPDATE dishes SET price = 1 WHERE id = 'D0005'")
    user = shopper()
    order_for(user, quantity=2)  # exactly 2000: nothing extra is asked

    user.change("D0001", 2)
    user.change("D0005")
    body = preview(user)
    assert (body["total"], body["approvals_needed"]) == (2001, ["over_2000"])
    error = place(user, body["confirmation_id"], status=409)
    assert error["approvals_needed"] == ["over_2000"]
    assert "again" in error["detail"]
    assert place(user, body["confirmation_id"], approvals=["over_2000"])["total"] == 2001


def test_one_approval_does_not_stand_in_for_another(shopper, session):
    user = shopper(budget=500)
    user.change("D0001", 6)
    token = preview(user)["confirmation_id"]
    missing = place(user, token, status=409, approvals=["over_default_budget"])
    assert missing["approvals_needed"] == ["over_2000"]
    missing = place(user, token, status=409, approvals=["over_2000"])
    assert missing["approvals_needed"] == ["over_default_budget"]
    assert count(session) == 0
    place(user, token, approvals=["over_default_budget", "over_2000"])


def test_approvals_cannot_override_a_stated_limit(shopper, session):
    user = shopper()
    user.change("D0001", 3)
    token = preview(user)["confirmation_id"]
    user.limits(max_total=500)
    error = place(user, token, status=409, approvals=["over_default_budget", "over_2000"])
    assert "over_request_limit" in error["reasons"]
    assert count(session) == 0


# Status, history and cancelling


def statuses(order):
    return [event["status"] for event in order["history"]]


@pytest.mark.parametrize(
    ("elapsed", "status", "cancellable"),
    [
        (0, "PLACED", True), (31, "ACCEPTED", True), (61, "PREPARING", True),
        (181, "OUT_FOR_DELIVERY", False), (301, "DELIVERED", False), (99999, "DELIVERED", False),
    ],
)
def test_the_simulator_moves_the_order_along(shopper, session, elapsed, status, cancellable):
    user = shopper()
    order = order_for(user)
    age_order(session, order["id"], elapsed)
    seen = user.request("GET", f"/api/orders/{order['id']}")
    flow = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert (seen["status"], seen["can_cancel"]) == (status, cancellable)
    assert statuses(seen) == flow[: flow.index(status) + 1]
    placed = datetime.fromisoformat(seen["placed_at"])
    offsets = [
        (datetime.fromisoformat(event["at"]) - placed).total_seconds() for event in seen["history"]
    ]
    assert offsets == [0, 30, 60, 180, 300][: len(offsets)]
    assert user.request("GET", f"/api/orders/{order['id']}") == seen


@pytest.mark.parametrize("elapsed", [0, 31, 61])
def test_cancelling_in_time_stops_the_order_for_good(shopper, session, elapsed):
    user = shopper()
    order = order_for(user)
    age_order(session, order["id"], elapsed)
    cancelled = user.request("POST", f"/api/orders/{order['id']}/cancel")
    assert (cancelled["status"], cancelled["can_cancel"]) == ("CANCELLED", False)
    assert statuses(cancelled)[-1] == "CANCELLED"
    age_order(session, order["id"], 99999)
    assert user.request("GET", f"/api/orders/{order['id']}")["status"] == "CANCELLED"
    # Cancelling again changes nothing.
    again = user.request("POST", f"/api/orders/{order['id']}/cancel")
    assert statuses(again) == statuses(cancelled)


@pytest.mark.parametrize(("elapsed", "status"), [(181, "OUT_FOR_DELIVERY"), (301, "DELIVERED")])
def test_cancelling_too_late_is_refused(shopper, session, elapsed, status):
    user = shopper()
    order = order_for(user)
    age_order(session, order["id"], elapsed)
    error = user.request("POST", f"/api/orders/{order['id']}/cancel", status=409)
    assert error["reasons"] == ["too_late_to_cancel"]
    assert user.request("GET", f"/api/orders/{order['id']}")["status"] == status


def test_order_history_is_newest_first_and_paged(shopper, session):
    user = shopper()
    placed = []
    for age in (400, 200, 0):
        order = order_for(user)
        age_order(session, order["id"], age)
        placed.append(order["id"])
    body = user.request("GET", "/api/orders")
    assert [order["id"] for order in body["items"]] == placed[::-1]
    assert [order["status"] for order in body["items"]] == ["PLACED", "OUT_FOR_DELIVERY", "DELIVERED"]
    page = user.request("GET", "/api/orders?limit=1&offset=1")
    assert ([order["id"] for order in page["items"]], page["total"]) == ([placed[1]], 3)
    user.request("GET", "/api/orders?limit=0", status=422)


# Access


def test_orders_are_private(shopper, session):
    owner, other = shopper(), shopper()
    order = order_for(owner)
    missing = other.request("GET", f"/api/orders/{uuid.uuid4()}", status=404)
    assert other.request("GET", f"/api/orders/{order['id']}", status=404) == missing
    assert other.request("POST", f"/api/orders/{order['id']}/cancel", status=404) == missing
    assert other.request("GET", "/api/orders") == {"items": [], "total": 0, "limit": 20, "offset": 0}
    assert owner.request("GET", f"/api/orders/{order['id']}")["status"] == "PLACED"


@pytest.mark.parametrize("order_id", ["1", "not-an-id", "%00"])
def test_malformed_order_ids_are_404(shopper, order_id):
    body = shopper().request("GET", f"/api/orders/{order_id}", status=404)
    assert body == {"detail": "Order not found"}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/api/orders/preview"), ("POST", "/api/orders"), ("GET", "/api/orders"),
        ("GET", f"/api/orders/{uuid.uuid4()}"), ("POST", f"/api/orders/{uuid.uuid4()}/cancel"),
    ],
)
def test_a_token_is_required(client, method, path):
    body = {"confirmation_id": "x"} if path == "/api/orders" and method == "POST" else {}
    assert client.request(method, path, json=body).status_code == 401


# Simultaneous requests and failures, using real separate database connections


def test_simultaneous_placements_create_one_order(concurrent_client, session):
    user = Shopper(concurrent_client)
    user.change("D0001")
    token = preview(user)["confirmation_id"]
    send = status_of(user, "POST", "/api/orders", {"confirmation_id": token})
    assert sorted(in_parallel([send] * 8)) == [201] + [409] * 7
    assert user.request("GET", "/api/orders")["total"] == 1


def test_two_confirmations_for_one_cart_create_one_order(concurrent_client):
    user = Shopper(concurrent_client)
    user.change("D0001")
    tokens = [preview(user)["confirmation_id"] for _ in range(4)]
    codes = in_parallel(
        [status_of(user, "POST", "/api/orders", {"confirmation_id": token}) for token in tokens]
    )
    assert sorted(codes) == [201, 409, 409, 409]
    assert user.request("GET", "/api/orders")["total"] == 1


def test_a_cart_change_during_placement_never_alters_the_order(concurrent_client):
    for _ in range(3):
        user = Shopper(concurrent_client)
        user.change("D0001")
        token = preview(user)["confirmation_id"]
        placed, _ = in_parallel(
            [
                status_of(user, "POST", "/api/orders", {"confirmation_id": token}),
                status_of(user, "POST", "/api/cart/items", {"dish_id": "D0005"}),
            ]
        )
        found = user.request("GET", "/api/orders")["items"]
        assert [order["total"] for order in found] == ([343] if placed == 201 else [])
        # Whichever came first, the added dish is still in the cart.
        assert "D0005" in quantities(user.cart())


def test_simultaneous_tracking_and_cancelling(concurrent_client):
    user = Shopper(concurrent_client)
    order = order_for(user)
    path = f"/api/orders/{order['id']}"
    actions = [status_of(user, "GET", path, None), status_of(user, "POST", path + "/cancel", None)]
    assert set(in_parallel(actions * 4)) == {200}
    assert statuses(user.request("GET", path)) == ["PLACED", "CANCELLED"]


@pytest.mark.parametrize("step", ["_add_order", "write_cart"])
def test_a_failure_during_placement_undoes_everything(concurrent_client, engine, monkeypatch, step):
    user = Shopper(concurrent_client)
    user.change("D0001", 2)
    before = user.cart()
    token = preview(user)["confirmation_id"]
    original = getattr(orders, step)

    def fail_after_writing(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("simulated crash")

    with monkeypatch.context() as patch:
        patch.setattr(orders, step, fail_after_writing)
        response = TestClient(app, raise_server_exceptions=False).post(
            "/api/orders", headers=user.headers, json={"confirmation_id": token}
        )
    assert response.status_code == 500
    assert "simulated" not in response.text
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(Order)) == 0
        assert connection.scalar(select(func.count()).select_from(OrderEvent)) == 0
        assert connection.scalar(select(Confirmation.consumed_at)) is None
    assert user.cart() == before
    # The same confirmation still works once the fault is gone.
    assert place(user, token)["total"] == 686


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE dishes SET price = 1 WHERE id = 'D0001'",
        "UPDATE restaurants SET is_open = false WHERE id = 'R001'",
        "UPDATE profiles SET diet = 'jain'",
    ],
)
def test_nothing_can_change_between_the_final_check_and_saving(
    concurrent_client, engine, monkeypatch, statement
):
    user = Shopper(concurrent_client)
    user.change("D0001")
    token = preview(user)["confirmation_id"]
    original = orders._add_order
    blocked = []

    def change_from_another_connection(*args):
        with engine.connect() as connection:
            connection.execute(text("SET lock_timeout = '100ms'"))
            try:
                connection.execute(text(statement))
            except OperationalError:
                blocked.append(True)
        return original(*args)

    monkeypatch.setattr(orders, "_add_order", change_from_another_connection)
    assert place(user, token)["total"] == 343
    assert blocked == [True]


def test_preview_can_carry_a_limit_the_user_revised(shopper):
    user = shopper()
    user.change("D0001", 2)
    user.limits(max_total=400)
    assert preview(user, status=409)["reasons"] == ["over_request_limit"]
    place(user, preview(user, revised_max_total=686)["confirmation_id"])
