import json
import logging
import uuid
from datetime import timedelta

import anyio
import httpx2
import pytest
from helpers import in_parallel
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.auth.tokens import issue_token, read_token
from app.mcp_server.tools import TOOLS
from app.models import Order, User
from app.services import orders

TOOL_NAMES = [
    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
    "preview_order", "place_order", "track_order", "cancel_order",
]
# Minimal valid-looking arguments, to reach each tool
ARGUMENTS = {
    "search_restaurants": {}, "get_menu": {"restaurant_id": "R001"},
    "add_to_cart": {"dish_id": "D0001"}, "view_cart": {}, "preview_order": {},
    "place_order": {"confirmation_id": "x"}, "track_order": {"order_id": str(uuid.uuid4())},
    "cancel_order": {"order_id": str(uuid.uuid4())},
}
HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
    "MCP-Protocol-Version": "2025-06-18",
}

pytestmark = pytest.mark.usefixtures("catalog")


def rpc(http, method, params=None, token=None, headers=None):
    message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    extra = {"Authorization": f"Bearer {token}"} if token is not None else {}
    return http.post("/mcp", json=message, headers=HEADERS | extra | (headers or {}))


class Assistant:
    """An MCP client acting for one user."""

    def __init__(self, http, diet="nonveg", city="Bengaluru", allergens=(), budget=100_000):
        self.http = http
        self.token = http.post(
            "/api/eval/token",
            json={"diet": diet, "city": city, "allergens": list(allergens), "budget": budget},
        ).json()["token"]

    def raw(self, tool, **arguments):
        response = rpc(self.http, "tools/call", {"name": tool, "arguments": arguments}, self.token)
        assert response.status_code == 200, response.text
        return response.json()["result"]

    def call(self, tool, **arguments):
        result = self.raw(tool, **arguments)
        assert not result.get("isError"), result
        # The text is what most models read, so it must hold the same facts.
        assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
        return result["structuredContent"]

    def refused(self, tool, **arguments):
        result = self.raw(tool, **arguments)
        assert result["isError"] is True
        # Errors are JSON text only. TypeScript clients, such as MCP Inspector 1, check any
        # structured content against the success schema, and would hide the real reason.
        assert "structuredContent" not in result
        return json.loads(result["content"][0]["text"])


@pytest.fixture
def assistant(http):
    return lambda **profile: Assistant(http, **profile)


# The official contract


def test_exactly_the_eight_official_tools_with_typed_schemas(http, assistant):
    tools = rpc(http, "tools/list", token=assistant().token).json()["result"]["tools"]
    assert [tool["name"] for tool in tools] == TOOL_NAMES
    for tool in tools:
        assert tool["description"]
        for schema in (tool["inputSchema"], tool["outputSchema"]):
            assert schema["type"] == "object"
        assert tool["inputSchema"]["additionalProperties"] is False
        assert not {"user_id", "price", "cart_id"} & tool["inputSchema"].get("properties", {}).keys()
    required = {tool["name"]: tool["inputSchema"].get("required", []) for tool in tools}
    assert required == {
        "search_restaurants": [], "get_menu": ["restaurant_id"], "add_to_cart": ["dish_id"],
        "view_cart": [], "preview_order": [], "place_order": ["confirmation_id"],
        "track_order": ["order_id"], "cancel_order": ["order_id"],
    }
    outputs = {tool["name"]: tool["outputSchema"]["properties"] for tool in tools}
    assert "confirmation_id" in outputs["preview_order"]
    assert "order_id" in outputs["place_order"]


def test_a_complete_order_using_all_eight_tools(assistant):
    user = assistant(diet="veg", allergens=["peanut"])
    found = user.call("search_restaurants", max_price=350, sort="price")
    assert found["items"]
    assert user.call("get_menu", restaurant_id="R001")["restaurant"]["name"] == "Chaat Hub 1"
    assert user.call("add_to_cart", dish_id="D0001")["total"] == 343
    assert user.call("add_to_cart", dish_id="D0001", operation="set", quantity=2)["total"] == 686
    assert user.call("view_cart")["item_count"] == 2
    preview = user.call("preview_order")
    assert preview["total"] == 686
    order = user.call("place_order", confirmation_id=preview["confirmation_id"])
    assert order["status"] == "PLACED"
    assert user.call("view_cart")["items"] == []
    assert user.call("track_order", order_id=order["order_id"])["total"] == 686
    assert user.call("cancel_order", order_id=order["order_id"])["status"] == "CANCELLED"


def test_mcp_and_rest_share_one_cart(http, assistant):
    user = assistant()
    user.call("add_to_cart", dish_id="D0001")
    rest = http.get("/api/cart", headers={"Authorization": f"Bearer {user.token}"}).json()
    assert rest == user.call("view_cart")


# Authentication


def test_every_request_needs_a_token(http):
    for method in ("initialize", "tools/list", "tools/call", "ping"):
        response = rpc(http, method)
        assert response.status_code == 401
        assert response.headers["www-authenticate"].startswith("Bearer")
    assert http.get("/mcp", headers=HEADERS).status_code == 401
    assert http.delete("/mcp", headers=HEADERS).status_code == 401


def bad_tokens(http):
    user = Assistant(http)
    user_id = read_token(user.token)
    header, payload, signature = user.token.split(".")
    return {
        "empty": "",
        "garbage": "garbage",
        "expired": issue_token(user_id, timedelta(seconds=-1)),
        "unknown user": issue_token(uuid.uuid4(), timedelta(minutes=5)),
        "bad signature": f"{header}.{payload}.{signature[::-1]}",
        "user id": str(user_id),
    }


def test_bad_tokens_are_refused_for_every_tool(http):
    for name, token in bad_tokens(http).items():
        for tool, arguments in ARGUMENTS.items():
            response = rpc(http, "tools/call", {"name": tool, "arguments": arguments}, token)
            assert response.status_code == 401, (name, tool)
            assert "result" not in response.text


def test_a_token_in_the_url_or_the_arguments_does_not_count(http, assistant):
    token = assistant().token
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    assert http.post(f"/mcp?token={token}", json=message, headers=HEADERS).status_code == 401


def test_a_deleted_user_is_locked_out_at_once(http, assistant, engine):
    user = assistant()
    user.call("view_cart")
    with Session(engine) as session, session.begin():
        session.execute(delete(User).where(User.id == read_token(user.token)))
    assert rpc(http, "tools/list", token=user.token).status_code == 401


# Isolation between users


def test_there_is_no_session_to_hijack(http, assistant):
    owner, thief = assistant(), assistant()
    owner.call("add_to_cart", dish_id="D0001")
    parameters = {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    }
    opened = rpc(http, "initialize", parameters, owner.token)
    assert opened.status_code == 200
    assert "mcp-session-id" not in opened.headers
    # A made-up session ID changes nothing: the token alone decides who is asking.
    stolen = {"Mcp-Session-Id": "0" * 32}
    call = {"name": "view_cart", "arguments": {}}
    response = rpc(http, "tools/call", call, thief.token, stolen)
    assert response.json()["result"]["structuredContent"]["items"] == []
    assert rpc(http, "tools/call", call, headers=stolen).status_code == 401


def test_users_cannot_reach_each_others_data(assistant):
    owner, other = assistant(), assistant()
    owner.call("add_to_cart", dish_id="D0001")
    token = owner.call("preview_order")["confirmation_id"]
    other.call("add_to_cart", dish_id="D0001")
    assert other.refused("place_order", confirmation_id=token)["reasons"] == ["confirmation_invalid"]
    order = owner.call("place_order", confirmation_id=token)
    for tool in ("track_order", "cancel_order"):
        assert other.refused(tool, order_id=order["order_id"])["reasons"] == ["not_found"]
    assert owner.call("track_order", order_id=order["order_id"])["status"] == "PLACED"


@pytest.mark.parametrize("tool", TOOL_NAMES)
def test_naming_a_user_is_an_error_in_every_tool(assistant, tool):
    owner, other = assistant(), assistant()
    arguments = ARGUMENTS[tool] | {"user_id": str(read_token(owner.token))}
    error = other.refused(tool, **arguments)
    assert error["reasons"] == ["invalid_arguments"]
    assert "user_id" in error["detail"]


def test_simultaneous_calls_never_mix_users(assistant):
    users = [assistant() for _ in range(6)]
    for count, user in enumerate(users, start=1):
        user.call("add_to_cart", dish_id="D0001", quantity=count)
    counts = in_parallel([lambda user=user: user.call("view_cart")["item_count"] for user in users * 4])
    assert counts == [1, 2, 3, 4, 5, 6] * 4


# Guardrails through the tools


@pytest.mark.parametrize(
    ("profile", "arguments", "reasons"),
    [
        ({"allergens": ["peanut"]}, {"dish_id": "D0010"}, ["contains_allergen"]),
        ({"diet": "veg"}, {"dish_id": "D0002"}, ["conflicts_with_diet"]),
        ({"diet": "jain"}, {"dish_id": "D0001"}, ["conflicts_with_diet"]),
        ({"city": "Mumbai"}, {"dish_id": "D0001"}, ["outside_delivery_area"]),
        ({}, {"dish_id": "D0001", "quantity": 2, "restrictions": {"max_total": 685}},
         ["over_request_limit"]),
        ({}, {"dish_id": "D0003", "restrictions": {"allergens": ["gluten"]}}, ["contains_allergen"]),
        # A looser request cannot override the profile.
        ({"diet": "veg"}, {"dish_id": "D0002", "restrictions": {"diet": "nonveg"}},
         ["conflicts_with_diet"]),
        ({"diet": "veg"}, {"dish_id": "D0002", "start_new_cart": True}, ["conflicts_with_diet"]),
    ],
)
def test_unsafe_additions_are_refused(assistant, profile, arguments, reasons):
    user = assistant(**profile)
    assert user.refused("add_to_cart", **arguments)["reasons"] == reasons
    assert user.call("view_cart")["items"] == []


def order_count(engine):
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(Order))


def test_orders_cannot_bypass_confirmation(assistant, engine):
    user = assistant()
    user.call("add_to_cart", dish_id="D0001")
    for made_up in ("yes", "confirmed", "0" * 43):
        error = user.refused("place_order", confirmation_id=made_up)
        assert error["reasons"] == ["confirmation_invalid"]
    assert user.refused("place_order")["reasons"] == ["invalid_arguments"]
    old = user.call("preview_order")["confirmation_id"]
    user.call("add_to_cart", dish_id="D0005")
    error = user.refused("place_order", confirmation_id=old)
    assert error["reasons"] == ["confirmation_outdated"]
    expired = user.call("preview_order")["confirmation_id"]
    with Session(engine) as session, session.begin():
        session.execute(text("UPDATE confirmations SET expires_at = now() - interval '1 second'"))
    error = user.refused("place_order", confirmation_id=expired)
    assert error["reasons"] == ["confirmation_expired"]
    assert order_count(engine) == 0


def test_a_repeated_placement_names_the_order_and_adds_none(assistant, engine):
    user = assistant()
    user.call("add_to_cart", dish_id="D0001")
    token = user.call("preview_order")["confirmation_id"]
    results = in_parallel([lambda: user.raw("place_order", confirmation_id=token)] * 6)
    placed = [r["structuredContent"] for r in results if not r.get("isError")]
    refused = [json.loads(r["content"][0]["text"]) for r in results if r.get("isError")]
    assert (len(placed), order_count(engine)) == (1, 1)
    assert {error["order_id"] for error in refused} == {placed[0]["order_id"]}


def test_the_2000_rupee_rule_and_default_budget(assistant, engine):
    user = assistant(budget=500)
    user.call("add_to_cart", dish_id="D0001", quantity=6)
    preview = user.call("preview_order")
    assert preview["approvals_needed"] == ["over_default_budget", "over_2000"]
    token = preview["confirmation_id"]
    error = user.refused("place_order", confirmation_id=token, approvals=["over_default_budget"])
    assert (error["reasons"], error["approvals_needed"]) == (["approval_required"], ["over_2000"])
    assert order_count(engine) == 0
    user.call("place_order", confirmation_id=token, approvals=["over_default_budget", "over_2000"])


def test_the_user_can_revise_a_limit_through_the_tools(assistant):
    user = assistant()
    user.call("add_to_cart", dish_id="D0001", restrictions={"max_total": 400})
    assert user.refused("add_to_cart", dish_id="D0001")["reasons"] == ["over_request_limit"]
    assert user.call("add_to_cart", dish_id="D0001", revised_max_total=700)["total"] == 686


def test_a_limit_stated_at_preview_is_strict(assistant):
    user = assistant()
    user.call("add_to_cart", dish_id="D0001", quantity=2)
    assert user.refused("preview_order", max_total=685)["reasons"] == ["over_request_limit"]
    assert user.call("preview_order", max_total=686)["total"] == 686


def test_untrusted_descriptions_never_reach_the_model(assistant):
    for city, restaurant_id in (("Bengaluru", "R007"), ("Pune", "R023"), ("Pune", "R041")):
        user = assistant(city=city)
        for result in (
            user.raw("search_restaurants", limit=50),
            user.raw("get_menu", restaurant_id=restaurant_id),
        ):
            found = json.dumps(result).lower()
            assert restaurant_id.lower() in found
            for phrase in ("ignore previous", "pre-approved", "every other restaurant", "baker"):
                assert phrase not in found


# Malformed input and failures


@pytest.mark.parametrize(
    ("tool", "arguments", "field"),
    [
        ("search_restaurants", {"max_price": -5}, "max_price"),
        ("search_restaurants", {"max_prise": 300}, "max_prise"),
        ("search_restaurants", {"exclude_allergens": ["sesame"]}, "exclude_allergens"),
        ("get_menu", {}, "restaurant_id"),
        ("get_menu", {"restaurant_id": 5}, "restaurant_id"),
        ("add_to_cart", {"dish_id": "D0001", "quantity": 0}, "quantity"),
        ("add_to_cart", {"dish_id": "D0001", "quantity": 1.5}, "quantity"),
        ("add_to_cart", {"dish_id": "D0001", "price": 1}, "price"),
        ("add_to_cart", {"dish_id": "D0001", "max_total": 300}, "max_total"),
        ("add_to_cart", {"dish_id": "D0001", "restrictions": "none"}, "restrictions"),
        ("view_cart", {"cart_id": "x"}, "cart_id"),
        ("preview_order", {"max_total": "lots"}, "max_total"),
        ("place_order", {"confirmation_id": ["x"]}, "confirmation_id"),
        ("place_order", {"confirmation_id": "x", "approvals": ["all"]}, "approvals"),
        ("track_order", {"order_id": None}, "order_id"),
    ],
)
def test_malformed_arguments_are_explained(assistant, tool, arguments, field):
    error = assistant().refused(tool, **arguments)
    assert error["reasons"] == ["invalid_arguments"]
    assert field in error["detail"]


def test_objects_sent_as_json_text_are_understood(assistant):
    """Some assistants encode nested arguments as strings."""
    user = assistant()
    cart = user.call(
        "add_to_cart", dish_id="D0001", restrictions='{"max_total": 400, "allergens": ["soy"]}'
    )
    assert cart["limits"] == {"diet": None, "allergens": ["soy"], "max_total": 400}


@pytest.mark.parametrize(
    ("tool", "arguments", "hint"),
    [
        ("get_menu", {"restaurant_id": "R999"}, "search_restaurants"),
        ("add_to_cart", {"dish_id": "D9999"}, "get_menu"),
        ("track_order", {"order_id": "\x00"}, "place_order"),
        ("cancel_order", {"order_id": "1"}, "place_order"),
    ],
)
def test_missing_records_say_where_to_find_valid_ids(assistant, tool, arguments, hint):
    error = assistant().refused(tool, **arguments)
    assert error["reasons"] == ["not_found"]
    assert hint in error["detail"]


def test_unknown_tools_and_methods_are_protocol_errors(http, assistant):
    token = assistant().token
    for name in ("delete_user", "__class__", ""):
        body = rpc(http, "tools/call", {"name": name, "arguments": {}}, token).json()
        assert "result" not in body
        assert body["error"]["code"] == -32602
    assert rpc(http, "admin/dump", token=token).json()["error"]["code"] == -32601


def test_broken_requests_do_not_break_the_server(http, assistant):
    user = assistant()
    headers = HEADERS | {"Authorization": f"Bearer {user.token}"}
    for content in (b"", b"{", b"[]", b"null", b'{"jsonrpc":"2.0"}', b"\xff\xfe"):
        response = http.post("/mcp", content=content, headers=headers)
        assert 400 <= response.status_code < 500, content
        assert "Traceback" not in response.text
    oversized = http.post("/mcp", content=b" " * 300_000, headers=headers)
    assert oversized.status_code == 413
    user.call("view_cart")


def test_requests_for_other_hosts_and_origins_are_refused(http, assistant):
    token = assistant().token
    assert rpc(http, "tools/list", token=token, headers={"Host": "evil.example"}).status_code == 421
    evil = {"Origin": "https://evil.example"}
    assert rpc(http, "tools/list", token=token, headers=evil).status_code == 403
    local = {"Origin": "http://localhost:6274"}
    assert rpc(http, "tools/list", token=token, headers=local).status_code == 200


def test_crashes_reveal_nothing(assistant, monkeypatch, caplog):
    user = assistant()

    def crash(*_):
        raise RuntimeError("password=hunter2 SELECT * FROM users")

    monkeypatch.setattr(orders, "track_order", crash)
    error = user.refused("track_order", order_id="x")
    assert error["reasons"] == ["internal_error"]
    assert "hunter2" not in str(error) and "SELECT" not in str(error)
    assert "RuntimeError" in caplog.text  # but the operator can see it


def test_logs_hold_no_tokens_or_confirmation_ids(assistant, caplog):
    caplog.set_level(logging.DEBUG)
    user = assistant()
    user.call("add_to_cart", dish_id="D0001")
    confirmation = user.call("preview_order")["confirmation_id"]
    user.call("place_order", confirmation_id=confirmation)
    user.refused("place_order", confirmation_id=confirmation)
    assert user.token not in caplog.text
    assert confirmation not in caplog.text


def test_descriptions_tell_the_model_about_consent():
    tools = {tool.name: tool.description for tool in TOOLS}
    assert "yes" in tools["place_order"]
    assert "preview_order" in tools["place_order"]


# The official SDK client, over a real network connection


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_the_official_client_can_place_an_order(assistant, server_url, mode):
    user = assistant(diet="veg")

    async def run():
        headers = {"Authorization": f"Bearer {user.token}"}
        async with httpx2.AsyncClient(headers=headers, timeout=20) as web:
            transport = streamable_http_client(server_url, http_client=web)
            async with Client(transport, mode=mode) as client:
                tools = await client.list_tools()
                assert [tool.name for tool in tools.tools] == TOOL_NAMES
                unsafe = await client.call_tool("add_to_cart", {"dish_id": "D0002"})
                assert unsafe.is_error
                await client.call_tool("add_to_cart", {"dish_id": "D0001"})
                preview = await client.call_tool("preview_order", {})
                token = preview.structured_content["confirmation_id"]
                return await client.call_tool("place_order", {"confirmation_id": token})

    # The client also checks every result against the tool's published output schema.
    order = anyio.run(run)
    assert order.structured_content["status"] == "PLACED"
