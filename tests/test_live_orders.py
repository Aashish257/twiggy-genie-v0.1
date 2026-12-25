"""Live order tracking: status changes are pushed, and only to the user they belong to."""

import asyncio
import json
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session
from test_agent import base_url, diner, model  # noqa: F401

from app.api import orders as orders_api
from app.auth.tokens import issue_token, read_token
from app.config import get_settings
from app.models import Order
from app.order_feed import MAX_STREAMS_PER_USER, OrderFeed, order_feed
from app.simulator.orders import next_change

pytestmark = pytest.mark.usefixtures("catalog")
START = datetime(2026, 12, 23, 12, tzinfo=UTC)


@pytest.fixture
def quick(monkeypatch):
    """An order is delivered within four seconds."""
    monkeypatch.setenv("SIMULATOR_STAGE_SECONDS", "1,2,3,4")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def buy(user, dish="D0001"):
    user.web.post("/api/cart/items", json={"dish_id": dish}).raise_for_status()
    preview = user.web.post("/api/orders/preview", json={}).json()
    placed = user.web.post(
        "/api/orders", json={"confirmation_id": preview["confirmation_id"], "approvals": []}
    )
    assert placed.status_code == 201, placed.text
    return placed.json()["order_id"]


def events(user, stop=lambda _: False):
    found, give_up = [], time.monotonic() + 8
    with user.web.stream("GET", "/api/orders/events") as response:
        assert response.status_code == 200, response.read()
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"] == "no-store"
        for line in response.iter_lines():
            assert time.monotonic() < give_up, "the stream should have ended by now"
            if line.startswith("data: "):
                found.append(json.loads(line[6:]))
                if stop(found[-1]):
                    break
    return found


@pytest.mark.parametrize(
    ("status", "seconds"),
    [("PLACED", 30), ("ACCEPTED", 60), ("PREPARING", 180), ("OUT_FOR_DELIVERY", 300),
     ("DELIVERED", None), ("CANCELLED", None)],
)  # fmt: skip
def test_the_next_change_is_known_in_advance(status, seconds):
    expected = None if seconds is None else START + timedelta(seconds=seconds)
    assert next_change(status, START, (30, 60, 180, 300)) == expected


def test_every_stage_arrives_when_it_happens_and_the_stream_ends(quick, diner):
    user = diner()
    order_id = buy(user)
    started = time.monotonic()
    found = events(user)
    assert 3 < time.monotonic() - started < 6
    assert found[-1] == {"type": "end"}
    states = [order["status"] for event in found[:-1] for order in event["orders"]]
    assert {order["order_id"] for event in found[:-1] for order in event["orders"]} == {order_id}
    assert states == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    last = found[-2]["orders"][0]
    assert [step["status"] for step in last["history"]] == [
        "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED",
    ]  # fmt: skip


def test_the_stream_ends_at_once_without_a_moving_order(diner):
    assert events(diner()) == [{"type": "end"}]


def test_a_cancellation_elsewhere_arrives_at_once(diner):
    user = diner()
    order_id = buy(user)

    def cancel():
        time.sleep(0.3)
        user_web = httpx.Client(base_url=user.web.base_url, headers=user.web.headers)
        user_web.post(f"/api/orders/{order_id}/cancel").raise_for_status()

    thread = threading.Thread(target=cancel)
    thread.start()
    started = time.monotonic()
    found = events(user)
    thread.join()
    assert time.monotonic() - started < 3  # Long before the regular look
    assert [event["orders"][0]["status"] for event in found[:-1]] == ["PLACED", "CANCELLED"]


def test_another_process_is_noticed_without_a_signal(diner, engine, monkeypatch):
    monkeypatch.setattr(orders_api, "KEEP_ALIVE_SECONDS", 0.2)
    user = diner()
    order_id = buy(user)

    def cancel_silently():
        time.sleep(0.3)
        with Session(engine) as session, session.begin():
            session.execute(
                update(Order).where(Order.id == uuid.UUID(order_id)).values(status="CANCELLED")
            )

    thread = threading.Thread(target=cancel_silently)
    thread.start()
    found = events(user)
    thread.join()
    assert found[-2]["orders"][0]["status"] == "CANCELLED"


def test_nobody_sees_the_orders_of_others(diner):
    owner, other = diner(), diner()
    mine, theirs = buy(owner), buy(other)
    first = events(owner, stop=lambda _: True)[0]["orders"]
    assert [order["order_id"] for order in first] == [mine] and mine != theirs


def test_a_stream_needs_a_session_and_ends_with_it(diner, monkeypatch):
    user = diner()
    assert httpx.get(f"{user.web.base_url}/api/orders/events").status_code == 401
    buy(user)
    # A cookie alone, as another website could cause it to be sent, is not enough.
    cookie = {"twiggy_session": user.token}
    assert httpx.get(f"{user.web.base_url}/api/orders/events", cookies=cookie).status_code == 401

    monkeypatch.setattr(orders_api, "KEEP_ALIVE_SECONDS", 0.3)
    short = issue_token(read_token(user.token), timedelta(seconds=2))
    user.web.headers["Authorization"] = f"Bearer {short}"
    found = events(user)
    assert found and found[-1]["type"] == "orders"  # Cut off, not finished


def test_streams_are_limited_and_places_are_given_back(diner, monkeypatch):
    monkeypatch.setattr(orders_api, "KEEP_ALIVE_SECONDS", 0.1)
    user = diner()
    buy(user)
    open_streams = []
    try:
        for _ in range(MAX_STREAMS_PER_USER):
            stream = user.web.stream("GET", "/api/orders/events")
            lines = stream.__enter__().iter_lines()
            next(lines)
            open_streams.append((stream, lines))
        with user.web.stream("GET", "/api/orders/events") as refused:
            assert refused.status_code == 429
    finally:
        for stream, _ in open_streams:
            stream.__exit__(None, None, None)
    for _ in range(50):
        with user.web.stream("GET", "/api/orders/events") as again:
            if again.status_code == 200:
                break
        time.sleep(0.1)
    assert again.status_code == 200


def test_closing_ends_every_stream():
    async def run():
        feed, user = OrderFeed(), uuid.uuid4()
        with feed.watching(user) as changed:
            feed.close()
            await asyncio.wait_for(changed.wait(), 1)
            assert feed.closing
        assert feed.has_room(user) and not feed._waiting
        feed.changed(user)  # Nobody is listening.

    asyncio.run(run())
    assert not order_feed.closing
