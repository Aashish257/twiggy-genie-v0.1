"""Recognises "where is my order?", "show my cart" and "show me more" without the language model.

Like a yes in consent.py, only a message that says this and nothing else counts. "Cancel the dosa",
"don't cancel it" and "cancel it and order a pizza" are left to the rest of Genie.
"""

import re
from dataclasses import dataclass
from typing import Literal

from app.domain import CITIES


@dataclass(frozen=True)
class OrderCommand:
    action: Literal["track", "cancel", "cart", "history", "place", "budget", "more", "best", "compare"]
    order_id: str | None = None
    points: bool = False  # "it": means the order on the screen, not just any
    what: str = ""  # "biryani" in "more biryani", or "cheapest" in "which is the cheapest?"
    follows: bool = False  # only makes sense right after a list, such as "next"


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
_SHOW = r"(?:(?:show|view|see|open|check|list|display)(?: me)?|what(?: is| s|s| are)?)"
_CART = (
    r"(?:(?:(?:show|view|see|open|check|display)(?: me)? )?(?:my|the) (?:cart|basket)"
    r"|(?:view|show) (?:cart|basket)"
    r"|what(?: is| s|s) (?:there )?in (?:my|the) (?:cart|basket)|what do i have in my (?:cart|basket))"
)
_PAST = r"(?:past|previous|earlier|old|older|recent|last)"
_HISTORY = (
    rf"(?:{_SHOW} (?:all )?(?:of )?my (?:{_PAST} )?orders|(?:all )?my {_PAST} orders|{_PAST} orders"
    rf"|(?:{_SHOW} )?(?:my |the )?order history|what (?:did i|have i) order(?:ed)? (?:last time|before|earlier|in the past))"
)
_CITY = rf"(?:{'|'.join(CITIES).lower()}|bangalore)"
_PLACE = (
    r"(?:(?:show me |tell me )?(?:what(?: is| s|s) )?my (?:saved |current )?(?:delivery )?(?:address|city|location)"
    r"|(?:change|update|edit|set) my (?:delivery )?(?:address|city|location)"
    # Only a plain address may follow. Anything that could be a wish or an allergy goes to Genie.
    rf"(?: to (?:{_CITY}|(?!.*\b(?:and|but|also|then|add|order|no|not|without|\w*allerg\w*)\b)\d+ (?:\w+ ?){{1,6}}))?)"
)
_BUDGET = r"(?:(?:show me |tell me )?what(?: is| s|s) my (?:usual |current )?budget)"
_OPTIONS = r"(?:options?|dishes|results|choices|suggestions|items|ones|of (?:them|these|those))"
_MORE = (
    rf"(?:(?:show|give|list|see|find)(?: me| us)?(?: some| the| any)? (?:more|other|others|next|rest|remaining)(?: {_OPTIONS})?"
    rf"|(?:some |any )?(?:more|other) {_OPTIONS}|(?:aur|और) (?:{_OPTIONS} )?(?:dikhao|dikha (?:do|dijiye)|dikhaiye|दिखाओ|दिखाइए)"
    r"|(?P<follows>more|next(?: page| ones?)?|anything else|what else(?: do you have| is there)?|aur kya (?:hai|h)|kuch aur)"
    # The rest has to be what the list was about, which only the chat knows.
    r"|(?:(?:show|give|list|see|find)(?: me| us)? )?(?:some )?more (?P<what>(?!of )\w+(?: \w+){0,4}?))"
)
_BEST = (
    r"(?:(?:which|what)(?: one| dish)?(?: is| s|s)? (?:the )?"
    r"(?P<what>cheapest|most expensive|spiciest|mildest|(?:best|highest|top) rated|fastest|quickest)"
    r"(?: one| dish| option)?(?: of all)?)"
)
_COMPARE = r"(?:compare (?:(?:all )?(?:of )?(?:these|them|those)|the (?:dishes|options))(?: dishes| options| ones| all)?|(?:inko|unko|in sabko) compare karo)"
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
    "cart": re.compile(rf"{_BEFORE}{_CART}{_AFTER}"),
    "history": re.compile(rf"{_BEFORE}{_HISTORY}{_AFTER}"),
    "place": re.compile(rf"{_BEFORE}{_PLACE}{_AFTER}"),
    "budget": re.compile(rf"{_BEFORE}{_BUDGET}{_AFTER}"),
    "more": re.compile(rf"{_BEFORE}{_MORE}{_AFTER}"),
    "best": re.compile(rf"{_BEFORE}{_BEST}{_AFTER}"),
    "compare": re.compile(rf"{_BEFORE}{_COMPARE}{_AFTER}"),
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
        return OrderCommand(action, ids[0].replace(" ", "-") if ids else None, bool(groups & {"it", "alone"}),
                            found.groupdict().get("what") or "", "follows" in groups)  # fmt: skip
    return None
