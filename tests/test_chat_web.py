"""What the web app relies on: streaming, recovery, bound confirm buttons and cookie sessions."""

import asyncio
import json
import threading
import time
import uuid
from datetime import timedelta

import httpx
import pytest
from test_agent import FIND, PREVIEW, add, base_url, diner, lost_replies, model  # noqa: F401

from app.auth.tokens import issue_token, read_token

pytestmark = pytest.mark.usefixtures("catalog")
SEARCH = [("search_restaurants", {"query": "masala dosa"})]


def stream(user, message, *steps, stop_after=None, **extra):
    """Send a message and return its events, or only the first few and then hang up."""
    user.model.steps = list(steps)
    events = []
    body = {"message": message, **extra}
    with user.web.stream("POST", "/api/chat/stream", json=body) as response:
        assert response.status_code == 200, response.read()
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
                if stop_after and stop_after(events[-1]):
                    break
    return events


def state(user, wait=False):
    for _ in range(100):
        found = user.web.get("/api/chat").json()
        if not wait or found["running"] is None:
            return found
        time.sleep(0.05)
    raise AssertionError("still running")


def button(user, reply, **extra):
    body = {"message": "yes", "confirms": reply["preview"]["ref"], **extra}
    return user.web.post("/api/chat", json=body).json()


# Streaming


def test_events_show_progress_and_end_with_the_whole_reply(diner):
    user = diner()
    events = stream(user, "what dosas do you have?", SEARCH, "Two good ones. Which one?")
    assert [e["type"] for e in events][-1] == "done"
    tools = [(e["tool"], e["state"]) for e in events if e["type"] == "tool"]
    assert tools == [(name, state) for name in ("view_cart", "search_restaurants")
                     for state in ("started", "done")]  # fmt: skip
    drafts = [e["text"] for e in events if e["type"] == "draft"]
    assert drafts[0] == "Two good ones."
    reply = events[-1]["reply"]
    assert reply["note"] == 'Two good ones. Which one?\n\nI show 4 of 15 matching dishes. Say "show me more" to see others.'
    assert reply["dishes"] and not reply["dishes_are_alternatives"]
    assert state(user)["exchanges"][-1]["reply"] == reply


@pytest.mark.parametrize(
    "text",
    ['Here is your order from Chaat Hub 1: Total: ₹286. Reply "yes" to order this. ',
     "Your order has been placed. ", "I've added it to your cart. ",
     "Shall I remove the peanut allergy? "],
)  # fmt: skip
def test_text_that_fails_the_checks_is_never_streamed(diner, text):
    user = diner()
    events = stream(user, "dosa?", text * 2, "Which one?")
    seen = " ".join(e["text"] for e in events if e["type"] == "draft")
    assert text.split()[-1] not in seen and "order" not in seen and "cart" not in seen
    assert events[-1]["reply"]["note"] == "Which one?"


def test_a_draft_is_withdrawn_when_the_model_goes_on_to_use_a_tool(diner):
    user = diner()
    events = stream(user, "dosa?", ("Let me look. One moment. ", SEARCH), "Which one?")
    drafts = [e["text"] for e in events if e["type"] == "draft"]
    assert "Let me look." in drafts and drafts[-1] == ""
    assert events[-1]["reply"]["note"] == 'Which one?\n\nI show 4 of 15 matching dishes. Say "show me more" to see others.'


def test_prices_come_only_from_the_app(diner):
    user = diner()
    listed = "Good choices:\n- Mysore Masala Dosa - ₹1\n\nThe best is ₹99. Which one?"
    reply = user.say("dosas under 400?", SEARCH, listed)
    assert "₹" not in reply["note"] and "Which one?" in reply["note"]
    for found in reply["dishes"]:
        dish = user.web.get(f"/api/dishes/{found['dish']['id']}").json()["dish"]
        assert found["dish"]["price"] == dish["price"] <= 400
        assert f"- {dish['name']}, {found['restaurant']['name']}: ₹{dish['price']}" in reply["text"]
    assert reply["limits"]["max_total"] == 400
    assert "₹1\n" not in reply["text"] and "₹99" not in reply["text"]
    # The model still remembers its own list, so that "the first one" keeps its meaning.
    user.say("the first", "Okay?")
    assert "Mysore Masala Dosa - ₹1" in json.dumps(
        [m.content for m in user.model.prompts[-1][0]], ensure_ascii=False
    )
    reply = user.say("how much is delivery?", "Delivery is ₹55.", "Delivery is ₹55.")
    assert "55" not in reply["text"]


def test_the_dish_the_model_names_first_has_the_first_card(diner):
    user = diner()
    names = [d["dish"]["name"] for d in user.say("dosa?", SEARCH, "Which?")["dishes"]]
    other = next(name for name in names if name not in names[0] and names[0] not in name)
    reply = user.say("dosa?", SEARCH, f"Try the {other}. Or something else?")
    assert reply["dishes"][0]["dish"]["name"] == other


# Interrupted connections


def test_an_order_is_finished_and_found_after_the_browser_goes_away(diner):
    user = diner()
    shown = user.say("dosa", FIND, add(), PREVIEW)
    request = {"request_id": str(uuid.uuid4()), "confirms": shown["preview"]["ref"]}
    stream(user, "yes", stop_after=lambda e: True, **request)
    after = state(user, wait=True)["exchanges"][-1]
    assert after["request_id"] == request["request_id"]
    assert after["reply"]["order"]["status"] == "PLACED"
    # Sending it again returns the same answer and does nothing else.
    again = stream(user, "yes", **request)
    assert again == [{"type": "done", "reply": after["reply"]}]
    assert len(user.orders()) == 1


def test_a_running_request_is_visible_and_blocks_others(diner):
    user = diner()
    started, release = threading.Event(), threading.Event()

    async def slow():
        started.set()
        await asyncio.to_thread(release.wait, 10)
        return "Hello?"

    request_id = str(uuid.uuid4())
    worker = threading.Thread(target=lambda: stream(user, "hi", slow, request_id=request_id))
    worker.start()
    assert started.wait(10)
    try:
        with httpx.Client(base_url=user.web.base_url, headers=user.web.headers) as other:
            assert other.get("/api/chat").json()["running"] == request_id
            for path in ("/api/chat", "/api/chat/stream"):
                blocked = other.post(path, json={"message": "yes"})
                assert blocked.status_code == 409 and blocked.json()["reasons"] == ["chat_busy"]
    finally:
        release.set()
        worker.join(20)
    assert state(user)["running"] is None


def test_an_uncertain_order_is_marked(diner, lost_replies):
    user = diner()
    shown = user.say("dosa", FIND, add(), PREVIEW)
    lost_replies["place_order"] = (True, 2)
    reply = button(user, shown)
    assert reply["uncertain"] and reply["order"] is None
    assert button(user, reply)["order"]["total"] == 343
    assert len(user.orders()) == 1


# Confirm buttons


def test_a_button_confirms_only_the_preview_it_belongs_to(diner):
    user = diner(budget=100)
    first = user.say("dosa", FIND, add(), PREVIEW)
    assert "confirmation_id" not in json.dumps(first["preview"])
    second = user.say("make it two", add(operation="set", quantity=2), PREVIEW)
    stale = button(user, first)
    assert stale["error"] == "preview_outdated" and user.orders() == []
    assert stale["preview"]["total"] == second["preview"]["total"] == 686

    asked = button(user, stale)
    assert asked["awaiting"] == "budget_approval"
    # A double click on the first question does not answer the second one.
    assert button(user, stale)["error"] == "preview_outdated" and user.orders() == []
    asked = button(user, user.web.get("/api/chat").json()["exchanges"][-1]["reply"])
    assert button(user, asked)["order"]["total"] == 686
    # Nor does a late click order again.
    assert len(user.orders()) == 1 and "already placed" in button(user, asked)["note"]
    assert len(user.orders()) == 1


def test_the_cart_can_be_reviewed_without_the_model(diner):
    user = diner()
    review = {"message": "Review my order", "review_order": True}
    empty = user.web.post("/api/chat", json=review).json()
    assert "empty" in empty["note"] and empty["preview"] is None
    user.web.post("/api/cart/items", json={"dish_id": "D0001"}).raise_for_status()
    reply = user.web.post("/api/chat", json=review).json()
    assert reply["preview"]["total"] == 343 and reply["model_use"]["calls"] == 0
    assert reply["note"] == ""  # Everything is in the preview.
    user.web.patch("/api/profile", json={"allergens": ["soy"], "diet": "jain"}).raise_for_status()
    reply = user.web.post("/api/chat", json=review).json()
    assert reply["preview"] is None and "conflicts with diet" in reply["note"]


def test_the_chat_can_be_restored_only_by_its_user(diner):
    first, second = diner(), diner()
    first.say("dosa", FIND, add(), PREVIEW)
    assert state(first)["exchanges"][0]["message"] == "dosa"
    assert state(second)["exchanges"] == []


# Cookie sessions

APP = {"X-Twiggy-App": "1"}


@pytest.fixture
def web(base_url):
    with httpx.Client(base_url=base_url, headers=APP) as client:
        yield client


def new_account():
    return {"email": f"{uuid.uuid4()}@example.com", "password": "correct horse",
            "profile": {"diet": "veg", "city": "Pune"}}  # fmt: skip


def test_the_web_app_signs_in_with_a_cookie_scripts_cannot_read(web, monkeypatch):
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "false")
    from app.config import get_auth_settings

    get_auth_settings.cache_clear()
    account = new_account()
    response = web.post("/api/session/signup", json=account)
    assert response.status_code == 204 and response.content == b""
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api" in cookie
    assert web.get("/api/profile").json()["city"] == "Pune"
    assert web.post("/api/chat", json={"message": "hi"}).status_code == 200

    # Without the header, a request may come from another website.
    assert httpx.get(web.base_url.join("/api/profile"), cookies=web.cookies).status_code == 401
    # MCP accepts bearer tokens only.
    assert web.post("/mcp", json={}).status_code == 401

    assert web.delete("/api/session").status_code == 204
    assert web.get("/api/profile").status_code == 401
    login = {"email": account["email"], "password": "wrong"}
    assert web.post("/api/session", json=login).status_code == 401
    assert web.post("/api/session/signup", json=account).status_code == 409
    login["password"] = account["password"]
    assert web.post("/api/session", json=login).status_code == 204
    assert web.get("/api/profile").status_code == 200

    user_id = read_token(web.cookies["twiggy_session"])
    old = {"Cookie": f"twiggy_session={issue_token(user_id, timedelta(seconds=-1))}"}
    assert httpx.get(web.base_url.join("/api/profile"), headers=APP | old).status_code == 401


def test_session_routes_refuse_other_websites_and_use_secure_cookies(web):
    for method, path in (("POST", "/api/session"), ("POST", "/api/session/signup"),
                         ("DELETE", "/api/session")):  # fmt: skip
        response = httpx.request(method, web.base_url.join(path), json=new_account())
        assert response.status_code == 403 and "set-cookie" not in response.headers
    response = web.post("/api/session/signup", json=new_account())
    assert "; secure" in response.headers["set-cookie"].lower()


@pytest.mark.parametrize("extra", [{"review_order": True}, {"confirms": "an-old-button"}])
def test_only_the_right_button_can_place_an_uncertain_order(diner, lost_replies, extra):
    user = diner()
    shown = user.say("dosa", FIND, add(), PREVIEW)
    lost_replies["place_order"] = (False, 2)  # The order never reached the server.
    assert button(user, shown)["uncertain"]
    reply = user.web.post("/api/chat", json={"message": "yes", **extra}).json()
    assert user.orders() == [] and not reply["uncertain"]
    assert button(user, reply)["order"]["total"] == 343
