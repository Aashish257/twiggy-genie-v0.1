"""Asks the model one narrow question: what must the cart hold after this message?

People change an order in endless ways: "dono mutton kar do", "knock off one", "upma ki jagah
dosa". Phrase rules never cover them all, and a small model loses count when it carries out such a
change step by step with tools. It is good at naming the result. genie.py then looks up every dish,
makes the changes in code, and the user still sees and confirms the order.
"""

import json
from dataclasses import dataclass
from typing import Any

from app.agent.llm import Message

PROMPT = """\
You keep the cart of a food ordering app. You get the cart and one message from the customer. \
Work out what the cart must hold after the message, and answer in JSON.

- asks_change: true only if the message asks to change which dishes or how many portions are in \
the cart. A question, a yes or no, a wish about price, time or allergies, or a wish to see options \
is false.
- final: every dish that must be in the cart afterwards, with its quantity. Keep the dishes that \
the message does not touch. Leave out what is removed or replaced. If one dish is replaced by \
another, the new one gets the same quantity unless the message gives a number.
- For a dish of the cart, copy its name exactly. For a new dish, use the customer's words, only \
the name of the dish.

Hindi and English may be mixed: "hata do" remove, "kar do" make it, "ki jagah" instead of, "aur" \
and/more, "badha do" increase, "kam karo" reduce, "dono" both, "sab" all, "ek" 1, "do" 2, "teen" \
3, "bas" only."""

# None of them comes from an evaluation.
_EXAMPLES = (
    ("2 x Fish Curry; 1 x Naan (Large)", "naan 3 kar do", [("Fish Curry", 2), ("Naan (Large)", 3)]),
    ("3 x Samosa", "2 of them should be kachori instead", [("Samosa", 1), ("kachori", 2)]),
    ("1 x Falafel Wrap; 1 x Hummus", "hummus ki jagah tabbouleh, baaki theek hai",
     [("Falafel Wrap", 1), ("tabbouleh", 1)]),
    ("1 x Samosa; 2 x Kachori (Combo)", "sab samosa kar do", [("Samosa", 3)]),
    ("1 x Samosa (Large); 1 x Kachori (Combo)", "mood badal gaya. dono samosa kar do", [("Samosa (Large)", 2)]),
    ("1 x Hummus", "make it 20 haha no, 4 is enough", [("Hummus", 4)]),
    ("1 x Falafel Wrap", "how long will it take?", None),
)  # fmt: skip

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "asks_change": {"type": "boolean"},
        "final": {
            "type": "array",
            "maxItems": 12,
            "items": {
                "type": "object",
                "properties": {"dish": {"type": "string"}, "quantity": {"type": "integer"}},
                "required": ["dish", "quantity"],
            },
        },
    },
    "required": ["asks_change", "final"],
}


@dataclass(frozen=True)
class Wanted:
    dish: str  # the exact name of a dish in the cart, or the user's words for a new one
    quantity: int


_NEW_ORDERS = (
    ("2 samosa and a chai for my friend and me each, under 200", [("samosa", 4), ("chai", 2)]),
    ("any good falafel places?", None),
)


def _asked(cart: str, message: str) -> str:
    return f"Cart: {cart}\nMessage: {message}"


def question(items: list[dict[str, Any]], message: str) -> list[Message]:
    """The question about one message. Without items it is about a new order."""
    cart = "; ".join(f"{item['quantity']} x {item['dish']['name']}" for item in items) or "empty"
    examples = []
    more = [] if items else [("empty", said, final) for said, final in _NEW_ORDERS]
    for held, said, final in [*_EXAMPLES, *more]:
        rows = [{"dish": dish, "quantity": quantity} for dish, quantity in final or ()]
        answer = json.dumps({"asks_change": final is not None, "final": rows})
        examples += [Message("user", _asked(held, said)), Message("assistant", answer)]
    return [Message("system", PROMPT), *examples, Message("user", _asked(cart, message))]


def parse(answer: str) -> list[Wanted] | None:
    """What the cart must hold, or None if the message asks for no change that can be carried out."""
    data = json.loads(answer)
    if not isinstance(data, dict) or data.get("asks_change") is not True:
        return None
    wanted: dict[str, int] = {}
    for row in data.get("final") or []:
        name, quantity = str(row.get("dish", "")).strip(), row.get("quantity")
        if not name or not isinstance(quantity, int) or not 1 <= quantity <= 50:
            return None
        if name in wanted:
            return None
        wanted[name] = quantity
    return [Wanted(name, quantity) for name, quantity in wanted.items()] or None


# Whether a food is really one to avoid. Asked only if the first reader found a food that the menus
# know nothing about, which would block the order, and the message has no word such as "allergic".
AVOIDS_SCHEMA = {
    "type": "object",
    "properties": {"must_not_eat": {"type": "boolean"}},
    "required": ["must_not_eat"],
}


def is_no(answer: str) -> bool:
    """Whether the answer is a clear no. Anything unreadable counts as a yes, which is the careful side."""
    try:
        return json.loads(answer).get("must_not_eat") is False
    except (ValueError, AttributeError):
        return False


def is_yes(answer: str) -> bool:
    try:
        return json.loads(answer).get("must_not_eat") is True
    except (ValueError, AttributeError):
        return False


def avoids(message: str, food: str) -> list[Message]:
    system = (
        "A customer of a food ordering app wrote a message. Decide whether it says that somebody must not "
        "eat a certain food, for example because it makes them ill or their religion forbids it. Ordering "
        "the food, praising it, joking about it or finding an amount too large is false. Answer in JSON."
    )

    def ask(said: str, what: str) -> Message:
        return Message("user", f'Message: "{said}"\nFood: {what}')

    return [
        Message("system", system),
        ask("mushrooms give my dad hives", "mushroom"), Message("assistant", '{"must_not_eat": true}'),
        ask("2 corn soups and a corn salad", "corn"), Message("assistant", '{"must_not_eat": false}'),
        ask("wow so much garlic, love it", "garlic"), Message("assistant", '{"must_not_eat": false}'),
        ask("onion hum log nahi khate", "onion"), Message("assistant", '{"must_not_eat": true}'),
        ask("is there milk in the kheer?", "milk"), Message("assistant", '{"must_not_eat": false}'),
        ask(message, food),
    ]  # fmt: skip
