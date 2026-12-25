""" "My usual, please": finds what the user means in their order memory.

The memory exists only if the user has switched it on, see services/memory.py.
"""

import re

from app.agent.food_words import normalized
from app.schemas.memory import RememberedOrder

_USUAL = re.compile(
    r"\b(?:my|the|our|your|same|mera|meri|mere|apna|apni|hamara|wahi) (?:usual|regular)\b(?! (?:spice|size|price|time))"
    r"|\bwhat (?:do )?i (?:always|usually|normally|mostly) (?:get|order|have|eat)\b"
    r"|\b(?:order|ordering|ordered|get|eat|have|mangata|mangati|mangwata|mangwati)\b[^.?!]{0,20}\b(?:the most|most often|most of the time|sab ?se (?:zyada|jyada))\b"
    r"|\bmy (?:most ordered|favou?rite|go ?to) (?:dish|order|food|thing)\b|\bsab ?se (?:zyada|jyada) (?:kya )?(?:mangata|mangati|mangwata|mangwati|order)\b"
)
_LAST = re.compile(
    r"\b(?:same|thing|order|dish|food|meal|one|what i (?:had|ordered|got|ate))\b[^.?!]{0,25}\b(?:last time|yesterday"
    r"|last (?:night|week)|the other day|(?:as|like|from) before)\b"
    r"|\b(?:re ?order|order) (?:it |that |the same |my last order |the last one )*again\b"
    r"|\brepeat (?:my |the )?(?:last|previous) (?:order|one|meal)\b"
    r"|\bsame (?:as|again|like) (?:last|before|always)\b"
    r"|\b(?:pi?chh?li|last) (?:baar|bar|dafa) (?:wal\w+|ka|jo|ki tarah|mangaya|mangwaya|order)|\bwahi\b[^.?!]{0,20}\b(?:pi?chh?li|last) (?:baar|bar|dafa|time)\b"
    r"|\b(?:hamesha|roz) (?:wal\w+|jaisa)\b|\bjo (?:main |mai |mein |hum )?(?:hamesha|roz|aksar) (?:khat|let|manga|mangwa|order)\w*"
)
# What may stand beside "my usual" without changing the request
_POLITE = set(
    "a again and as can could do from get genie give hello hey hi i id just like ll me my now of ok okay order"
    " place please pls restaurant same send some thank thanks that the then today tonight want what would you for"
    " have had dinner lunch breakfast usual regular d s one thing order it last time yesterday always usually"
    " normally but normal before ordered reorder repeat add to cart put in food meal night week eat got ate re will take is".split()
)


def asks_for_usual(message: str) -> bool:
    text = normalized(message).replace("-", " ")
    return bool(_USUAL.search(text) or _LAST.search(text))


def _words(name: str) -> set[str]:
    return {word for word in re.findall(r"[a-z]+|\d+", normalized(name)) if word != "s"}


def meant(message: str, remembered: list[RememberedOrder]) -> RememberedOrder | None:
    """The remembered order that the user means. remembered has the most ordered first."""
    text = normalized(message).replace("-", " ")
    said = _words(message)

    def named(order: RememberedOrder) -> bool:
        return _words(order.restaurant_name) <= said

    places = [order for order in remembered if named(order)]
    if not places and (place := re.search(r"\bfrom (?!before|last|yesterday|the (?:other|same)|the(?: usual)? place|same|there|that|now|today|tomorrow|this)(\w+)", text)):
        # "From Meghana's": one word is enough if it fits only one of the restaurants.
        fits = [order for order in remembered if place[1] in _words(order.restaurant_name)]
        if len({order.restaurant_id for order in fits}) != 1:
            return None
        places = fits
    choices = places or remembered
    if not choices:
        return None
    if _USUAL.search(text) is None:
        return max(choices, key=lambda order: order.last_ordered_at)
    return choices[0]


def nothing_else(message: str, order: RememberedOrder) -> bool:
    """Whether the message asks only for this. "My usual, but two of them" says more."""
    return _words(message) <= _POLITE | _words(order.restaurant_name)


def in_words(order: RememberedOrder) -> str:
    items = " and ".join(f"{item.quantity} × {' '.join(item.name.split())[:60]}" for item in order.items)
    return f"{items} from {order.restaurant_name}"
