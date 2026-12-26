"""What the model sees of the MCP tools.

The full schemas take about 3,200 tokens, too many for a 4,096-token context. Names and types
still come from the MCP server; only the choice of arguments and the wording are ours. Limits,
approvals and confirmation IDs are left out on purpose, because the model does not control them.
"""

from typing import Any

from mcp.types import Tool as ToolDescription

from app.agent.food_facts import contents
from app.agent.llm import Tool

# For each tool: what it does, and the arguments the model may use
_VIEWS: dict[str, tuple[str, dict[str, str]]] = {
    "search_restaurants": (
        "Find dishes that can be delivered now and fit the user's diet and allergies. Cuisines: South Indian, "
        "North Indian, Chinese, Street Food, Healthy, Seafood, Biryani, Desserts.",
        {
            "query": "1-3 words of a dish or restaurant name, e.g. masala dosa",
            "cuisine": "One of the cuisines above. Do not repeat it in query",
            "max_price": "Highest price of one dish, in rupees",
            "min_price": "Only if the user gave a price range",
            "max_eta": "Longest delivery time, in minutes",
            "min_spice": "3 for spicy",
            "max_spice": "1 for mild",
            "diet": "Only if this dish must follow it",
            "exclude_allergens": "",
            "sort": "",
        },
    ),
    "get_menu": (
        "List the dishes of one restaurant",
        {
            "restaurant_id": "e.g. R001, from a search result",
            "query": "Words of a dish name",
            "max_price": "",
            "min_spice": "",
            "max_spice": "",
        },
    ),
    "add_to_cart": (
        "Change the cart",
        {
            "dish_id": "e.g. D0001, from a search result, menu or the cart",
            "operation": "add more, set the exact quantity, or remove the dish",
            "quantity": "Not used by remove",
            "start_new_cart": "true empties the old cart first. Only after the user agrees",
        },
    ),
    "view_cart": ("Show the cart", {}),
    "preview_order": ("Show the user the final order and ask them to confirm it", {}),
    "place_order": ("Ask the app to order. It works only after the user has confirmed", {}),
    "track_order": ("Get the status of an order", {"order_id": "Leave out for the latest order"}),
    "cancel_order": (
        "Cancel an order, only if the user asks for that",
        {"order_id": "Leave out for the latest order"},
    ),
}


def _simplified(schema: dict[str, Any], definitions: dict[str, Any]) -> dict[str, Any]:
    if "$ref" in schema:
        schema = definitions[schema["$ref"].rsplit("/", 1)[-1]]
    for option in schema.get("anyOf", []):
        if option.get("type") != "null":
            return _simplified(option, definitions)
    simple = {key: schema[key] for key in ("type", "enum") if key in schema}
    if "items" in schema:
        simple["items"] = _simplified(schema["items"], definitions)
    return simple


def tools_for_model(published: list[ToolDescription]) -> list[Tool]:
    by_name = {tool.name: tool for tool in published}
    tools = []
    for name, (description, arguments) in _VIEWS.items():
        schema = by_name[name].input_schema
        properties = {}
        for argument, hint in arguments.items():
            properties[argument] = _simplified(
                schema["properties"][argument], schema.get("$defs", {})
            )
            if hint:
                properties[argument]["description"] = hint
        required = [key for key in schema.get("required", []) if key in properties]
        parameters = {"type": "object", "properties": properties, "required": required}
        tools.append(Tool(name, description, parameters))
    return tools


# Results, as short text

_STATUSES = {
    "PLACED": "waiting for the restaurant to accept it",
    "ACCEPTED": "the restaurant has accepted it",
    "PREPARING": "the food is being prepared",
    "OUT_FOR_DELIVERY": "on its way",
    "DELIVERED": "delivered",
    "CANCELLED": "it will not be delivered",
}


def _name(value: str) -> str:
    """Names come from restaurants, so keep them short and on one line."""
    return " ".join(value.split())[:60]


def dish_line(dish: dict[str, Any], restaurant: dict[str, Any] | None = None) -> str:
    parts = [
        dish["id"],
        _name(dish["name"]),
        f"₹{dish['price']}",
        dish["veg_type"],
        f"spice {dish['spice_level']}/5",
    ]
    if dish["eta_minutes"] is not None:
        parts.append(f"{dish['eta_minutes']} min")
    parts.append(f"rated {dish['rating']}")
    parts.append(contents(dish))
    if restaurant:
        parts.append(f"{_name(restaurant['name'])} ({restaurant['id']})")
    return " | ".join(parts)


def _hidden(data: dict[str, Any]) -> str:
    count = data["hidden_by_diet_or_allergens"]
    return f"\n{count} other matches are hidden: they conflict with this user's diet or allergies." * bool(
        count
    )


MAX_FOUND = 6  # A longer list costs context, and small models then read it out to the user.


def dishes_in(name: str, data: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Every (dish, restaurant) pair in a search result or menu."""
    if name == "search_restaurants":
        found = [(dish, item["restaurant"]) for item in data["items"] for dish in item["dishes"]]
        return found[:MAX_FOUND]
    return [(dish, data["restaurant"]) for dish in data["dishes"]]


def dishes_in_all(data: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Every pair of a wide search, for code that has to compare them all."""
    return [(dish, item["restaurant"]) for item in data["items"] for dish in item["dishes"]]


def describe_dishes(name: str, data: dict[str, Any]) -> str:
    found = dishes_in(name, data)
    if not found and data["hidden_by_diet_or_allergens"]:
        return (
            "Matching dishes exist, but every one conflicts with the user's diet or allergies. Give "
            "that as the reason, not the area."
        )
    if not found:
        return "No matching dish is available for delivery here."
    return "\n".join(dish_line(dish, place) for dish, place in found) + _hidden(data)


def describe_cart(cart: dict[str, Any]) -> str:
    if not cart["items"]:
        return "The cart is empty."
    lines = [
        f"{item['quantity']} x {_name(item['dish']['name'])} ({item['dish']['id']}), "
        f"spice {item['dish']['spice_level']}/5, {contents(item['dish'])}, ₹{item['line_total']}"
        for item in cart["items"]
    ]
    text = f"From {_name(cart['restaurant']['name'])} ({cart['restaurant']['id']}): "
    text += "; ".join(lines) + f". Total ₹{cart['total']}."
    if cart["problems"]:
        text += f" Problems: {', '.join(cart['problems'])}."
    return text


_UNDER_WAY = {"PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY"}


def describe_order(order: dict[str, Any], minutes: int | None = None) -> str:
    """minutes is the estimate the user was given when they ordered."""
    estimate = f" Estimated delivery time when you ordered: about {minutes} minutes."
    items = "; ".join(f"{item['quantity']} x {_name(item['name'])}" for item in order["items"])
    return (
        f"Order {order['order_id']} from {_name(order['restaurant_name'])}: {items}. "
        f"Total ₹{order['total']}. Status: {order['status']} ({_STATUSES[order['status']]})."
        + estimate * bool(minutes and order["status"] in _UNDER_WAY)
    )


def cart_text(cart: dict[str, Any]) -> str:
    """The cart for the user to look at. It asks nothing, so a later "yes" cannot order it."""
    lines = [f"Your cart from {_name(cart['restaurant']['name'])}:"]
    lines += [
        f"• {item['quantity']} × {_name(item['dish']['name'])}: ₹{item['line_total']} ({contents(item['dish'])})"
        + ", can't be ordered right now" * bool(item["unavailable_reasons"])
        for item in cart["items"]
    ]
    return "\n".join([*lines, f"Total: ₹{cart['total']}. Not ordered yet."])


def preview_text(preview: dict[str, Any]) -> str:
    """What the user agrees to. Written by code from the server's figures, never by the model."""
    lines = [f"Here is your order from {_name(preview['restaurant']['name'])}:"]
    lines += [
        f"• {item['quantity']} × {_name(item['dish']['name'])}: ₹{item['line_total']}"
        f" ({contents(item['dish'])})"
        for item in preview["items"]
    ]
    place = preview["delivery_address"] or f"{preview['delivery_city']} (no address saved)"
    lines.append(f"Total: ₹{preview['total']}. About {preview['eta_minutes']} minutes, to {place}.")
    if warning := budget_warning(preview["approvals_needed"]):
        lines.append(f"Please note: this total is {warning}.")
    lines.append('Reply "yes" to order this, or tell me what to change.')
    return "\n".join(lines)


def budget_warning(approvals: list[str]) -> str:
    words = {"over_default_budget": "over your usual budget", "over_2000": "over ₹2,000"}
    return " and ".join(words.get(approval, approval) for approval in approvals)
