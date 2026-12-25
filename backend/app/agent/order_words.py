"""Recognises "where is my order?" and "cancel my order" without the language model.

Like a yes in consent.py, only a message that says this and nothing else counts. "Cancel the dosa",
"don't cancel it" and "cancel it and order a pizza" are left to the rest of Genie.
"""

import re
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class OrderCommand:
    action: Literal["track", "cancel"]
    order_id: str | None = None
    points: bool = False  # "it": means the order on the screen, not just any


_ID = r"(?P<id>[0-9a-f]{8}(?: [0-9a-f]{4}){3} [0-9a-f]{12})"
_MY = r"(?:(?:my|the|this|that|mera|meri|mere)(?: (?:food|placed|current))? )"
_ORDER = rf"(?:(?:{_MY}?order(?: (?:id|number|no))?)(?: {_ID})?)"
_IT = r"(?P<it>it|that|this|isko|ise|usko|use)"
_WHAT = rf"(?:{_ORDER}|{_IT})"
_BEFORE = (
    r"(?:(?:hi|hey|hello|ok|okay|yes|yeah|haan|ji|please|pls|plz|sorry|genie|actually|bhai|yaar|just|kindly"
    r"|(?:can|could|will|would) you|i (?:want|need|would like|d like) (?:you )?to|i (?:want|need)) )*"
)
_AFTER = r"(?: (?:please|pls|plz|now|right now|immediately|for me|thanks|thank you|ji|bhai|yaar|jaldi|genie|sorry))*"
_KARO = r"(?:kar|karo|kardo|krdo|karna hai|karna h|kar (?:do|dijiye|de|dena))"
_CANCEL = (
    rf"(?:cancel {_WHAT}|{_WHAT} cancel {_KARO}|cancel {_KARO} {_WHAT}|cancel(?: {_KARO})?(?P<alone>)"
    r"|(?:मेरा |मेरे |यह |ये )?(?:ऑर्डर|आर्डर|ऑर्डर को) (?:कैंसिल|कैंसल|रद्द) (?:करो|कर दो|कर दीजिए|कर दें|करें))"
)
_FOOD = rf"(?:{_ORDER}|my food|mera khana|{_IT})"
_TRACK = (
    rf"(?:(?:where(?: is| s|s)?|track|(?:show|check|tell me|what(?: is| s|s)?) (?:the )?status of) {_FOOD}(?: now)?"
    rf"|(?:(?:show|check|tell me|what(?: is| s|s)?) )?(?:{_MY})?order(?: s)? status(?: kya (?:hai|h))?"
    rf"|(?:has|is|did) {_FOOD} (?:been )?(?:arrived?|delivered|come|here|on (?:its|the) way|ready)(?: yet)?"
    rf"|when (?:will|does|is) {_FOOD} (?:arrive|come|be (?:here|delivered)|arriving|coming|get here)"
    rf"|{_FOOD} (?:kahan|kaha|kidhar) (?:hai|h|tak pahuncha|pahuncha)"
    r"|(?:मेरा |मेरे )?(?:ऑर्डर|आर्डर|खाना) (?:कहाँ|कहां|किधर) (?:है|पहुँचा|पहुंचा))"
)
_ASKS_FOR_IT = re.compile(r"\b(?:can|could|will|would) you\b|\b(?:please|pls|plz)\b")


def _named_twice(pattern: str) -> re.Pattern[str]:
    """Python allows a group name only once, so every further use gets a number."""
    seen: dict[str, int] = {}

    def number(match: re.Match[str]) -> str:
        name = match[1]
        seen[name] = seen.get(name, 0) + 1
        return f"(?P<{name}{seen[name]}>"

    return re.compile(re.sub(r"\(\?P<(\w+)>", number, pattern))


_COMMANDS = {
    "track": _named_twice(rf"{_BEFORE}{_TRACK}{_AFTER}"),
    "cancel": _named_twice(rf"{_BEFORE}{_CANCEL}{_AFTER}"),
}


def order_command(message: str) -> OrderCommand | None:
    # Vowel signs of Hindi are not letters for Python, so only listed marks are removed.
    said = " ".join(re.sub(r"[\s.,!?;:#'’`\"“”()\-।]+", " ", message.lower()).split())
    for action, pattern in _COMMANDS.items():
        found = pattern.fullmatch(said)
        if not found:
            continue
        if action == "cancel" and "?" in message and not _ASKS_FOR_IT.search(said):
            return None  # "Cancel my order?" may only be a question.
        groups = {re.sub(r"\d+$", "", name) for name, value in found.groupdict().items() if value is not None}
        ids = [value for name, value in found.groupdict().items() if value and name.startswith("id")]
        return OrderCommand(action, ids[0].replace(" ", "-") if ids else None, bool(groups & {"it", "alone"}))
    return None
