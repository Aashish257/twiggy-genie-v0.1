"""Works out what "the second one" or "the first dish I asked about" refers to.

A small model loses count over a longer chat. The app knows exactly what it has shown and what the
user has asked about, so it looks the answer up. Anything ambiguous is left alone: the model then
sees the message as it is, and may ask.
"""

import re
from collections.abc import Callable, Sequence
from typing import Any

from app.agent.food_words import normalized

_ORDINALS = {
    "first": 0, "1st": 0, "former": 0, "original": 0, "earliest": 0, "top": 0,
    "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3, "fifth": 4, "5th": 4,
    "sixth": 5, "6th": 5, "last": -1, "latter": -1, "final": -1, "latest": -1,
}  # fmt: skip
_NUMBERS = {"one": 0, "two": 1, "three": 2, "four": 3, "five": 4, "six": 5}
_ORDINAL = "|".join(_ORDINALS)

_ASKED = r"(?:asked|enquired|inquired|mentioned|wanted|searched|looked|named|talked|brought up|spoke|started)"
_THING = r"(?:dish|thing|one|food|item|snack|meal)"
_ASKED_ABOUT = (
    # "the first dish I asked about"
    re.compile(rf"\b(?P<n>{_ORDINAL}) {_THING}? ?(?:that |which )?(?:i|we) (?:had |have |just )?{_ASKED}\b"),
    # "the dish I first asked about"
    re.compile(rf"\b(?:{_THING}|what) (?:that |which )?(?:i|we) (?P<n>first|originally|last) {_ASKED}\b"),
    # "the dish I asked about first", "what I wanted at the beginning"
    re.compile(
        rf"\b(?:{_THING}|what) (?:that |which )?(?:i|we) (?:had |have )?{_ASKED}(?: (?:about|for|you|of|with))*"
        r" (?P<n>first|originally|initially|last|(?:at|in|from) the (?:very )?(?:start|beginning))\b"
    ),
)

_PLACE_IN_LIST = re.compile(
    rf"(?<!\ba )(?<!\bone )\b(?P<n>{_ORDINAL}) (?:one|dish|option|item|choice|suggestion|of (?:them|these|those))\b"
    rf"|\b(?:the )(?P<n2>former|latter)\b"
    r"|(?:\b(?:option|number|choice) ?|#)(?P<n3>[1-6]|one|two|three|four|five|six)\b"
    rf"|^\W*(?:ok(?:ay)? |yes,? |i ll (?:take|have) )?(?:the )?(?P<n4>first|second|third|fourth|last)(?: please| then)?\W*$"
)
_OF_THEM = r"(?: (?:one|option|dish)\b| of (?:them|these|those|the)\b|(?: please)?\W*$)"
# Each names a figure on the dish cards, and which end of it is meant.
_COMPARED: tuple[tuple[str, Callable[[dict[str, Any]], Any]], ...] = (
    (r"(?:cheap|low)(?:est|er)(?: priced?)?", lambda dish: dish["price"]),
    (r"(?:most expensive|priciest|costliest|dearest)", lambda dish: -dish["price"]),
    (r"(?:spici(?:est|er)|hottest|most spicy)", lambda dish: -dish["spice_level"]),
    (r"(?:mild(?:est|er)|least spicy|less spicy)", lambda dish: dish["spice_level"]),
    (r"(?:(?:best|highest|higher|top|better)[ -]rated)", lambda dish: -dish["rating"]),
    (r"(?:fast(?:est|er)|quick(?:est|er))", lambda dish: dish["eta_minutes"] or 10_000),
)
_OTHER_ONE = re.compile(r"\bthe other (?:one|dish|option)\b")


# "... ho wahi", "... pahunche wo wala": the rest of "the one that is ..."
_WAHI = (
    r"(?: (?:h[oa]i?|pahunch\w*|aay?e\w*|aa jaye|milega|mile|wal[aei]|vaal[aei]|waal[aei]|w[oa]h?i?|usi|one|dish))*"
)
# The same in Hindi, as people type it. Translated first, so that one set of rules is enough.
_HINDI = (
    (r"pe?h?a?hl[aei]", "first"), (r"(?:doo?sr|dus+r)[aei]", "second"), (r"(?:tees|tis)r[aei]", "third"),
    (r"(?:chauth|chouth)[aei]", "fourth"), (r"(?:aakh?iri?|akhri|aakhri)", "last"),
    (rf"(?:jo )?sab ?se (?:zyada |jyada )?sast[aei]{_WAHI}", "cheapest one"),
    (rf"jo (?:zyada |jyada )?sast[aei]{_WAHI}", "cheapest one"), (rf"sast[aei] (?:wal|vaal|waal|val)[aei]{_WAHI}", "cheapest one"),
    (rf"(?:jo )?sab ?se (?:zyada |jyada )?(?:mahang|mehang)[aei]{_WAHI}", "most expensive one"),
    (rf"(?:jo )?sab ?se kam (?:teekh[aei]|tikh[aei]|spicy|mirchi){_WAHI}", "least spicy one"),
    (rf"(?:jo )?sab ?se (?:zyada |jyada )?(?:teekh[aei]|tikh[aei]|spicy){_WAHI}", "spiciest one"),
    (rf"(?:jo )?sab ?se (?:zyada |jyada )?(?:jaldi|tez|pehle){_WAHI}", "fastest one"),
    (rf"(?:jo )?sab ?se (?:accha|acha|achha|badhiya)(?: rating)?{_WAHI}", "best rated one"),
    (r"(?:wal|vaal|waal|val)[aei]", "one"),
)  # fmt: skip


# "Second last", "last but one", "neeche se doosra"
_FROM_END = (
    (r"(?:the )?(?:second|2nd) (?:from (?:the )?)?(?:last|bottom|end)(?: one| wal[aei])?|last but one|(?:neeche|niche|aakhir|end|last) se (?:doo?sr|dus+r)[aei](?: wal[aei])?", "last-but-1 one"),
    (r"(?:the )?(?:third|3rd) (?:from (?:the )?)?(?:last|bottom|end)(?: one| wal[aei])?|last but two|(?:neeche|niche|aakhir|end|last) se (?:tees|tis)r[aei](?: wal[aei])?", "last-but-2 one"),
)


def _in_english(message: str) -> str:
    text = normalized(message)
    for words, english in _FROM_END:
        text = re.sub(rf"\b(?:{words})\b", english, text)
    for hindi, english in _HINDI:
        text = re.sub(rf"\b{hindi}\b", english, text)
    return text


_IN_GROUP = re.compile(r"\b(?:(?P<middle>middle|beech|bich|beach wala)|(?P<first>former)|(?P<last>latter))\b")


def of_group(message: str, group: Sequence[str]) -> str | None:
    """Which of several dishes asked about together: "the middle one", "the latter"."""
    match = _IN_GROUP.search(_in_english(message))
    if not match or len(group) < 2 or (match["middle"] and len(group) % 2 == 0):
        return None
    return group[len(group) // 2 if match["middle"] else 0 if match["first"] else -1]


def compares_by(message: str) -> str | None:
    """ "price" for "the cheapest one", "eta" for "the fastest one": what the catalog can be sorted
    by, unless the user means only the dishes on the screen ("the cheapest of these")."""
    text = _in_english(message)
    if re.search(r"\bof (?:them|these|those|the)\b|\b(?:in|from) (?:your|the|this) list\b", text):
        return None
    if re.search(rf"\b(?:cheap|low)est{_OF_THEM}", text):
        return "price"
    return "eta" if re.search(rf"\b(?:fast|quick)est{_OF_THEM}", text) else None


def ranks_by(message: str) -> tuple[str, Callable[[dict[str, Any]], Any]] | None:
    """The figure for "the cheapest one" or "the best rated": what all dishes of a search can be
    compared by. "The cheapest of these" and "the cheaper one" mean only those on the screen."""
    text = _in_english(message)
    if re.search(r"\bof (?:them|these|those|the)\b|\b(?:in|from) (?:your|the|this) list\b", text):
        return None
    for words, figure in _COMPARED:
        match = re.search(rf"\b{words}{_OF_THEM}", text)
        if match and not re.match(r"\w+er\b", match[0]):
            return re.match(rf"{words}", match[0])[0], figure
    return None


_THAT = re.compile(
    r"\b(?:that|this|the same|same) (?:one|dish)\b|\b(?:of|get|take|have|want|add|order|with|do|send) (?:me )?"
    r"(?:that|those|this|these|it)\b(?! \w*(?:dish|place|restaurant))|^\W*(?:ok(?:ay)? )?(?:that|this|it)\W*$|\b(?:yahi|wahi|yehi)\b"
)


def means_the_last_one(message: str) -> bool:
    """ "2 of those", "ok, that one": the dish that the last answer was about."""
    return _THAT.search(normalized(message)) is not None


def _pick[T](items: Sequence[T], position: int) -> T | None:
    return items[position] if -len(items) <= position < len(items) else None


def asked_before(message: str, asked: Sequence[str]) -> tuple[str, str] | None:
    """The user's words, and the dish they asked about earlier. asked is first to last."""
    text = _in_english(message)
    for pattern in _ASKED_ABOUT:
        if match := pattern.search(text):
            word = match["n"]
            last = word in ("last", "latter", "final", "latest")
            position = _ORDINALS.get(word, -1 if last else 0)
            found = _pick(asked, position)
            return (match[0].strip(), found) if found else None
    return None


def one_of_shown(
    message: str, shown: Sequence[dict[str, Any]], in_cart: Sequence[str] = (), decide: bool = False
) -> tuple[str, dict[str, Any]] | None:
    """The user's words, and the dish they mean among those on the screen, in that order.

    decide: of two dishes at the same lowest price, take the better rated one."""
    text = _in_english(message)
    if not shown or any(pattern.search(text) for pattern in _ASKED_ABOUT):
        return None
    if match := re.search(r"\blast-but-([12]) one\b", text):
        dish = _pick(shown, -1 - int(match[1]))
        return ("that one, counted from the end", dish) if dish else None
    if match := _PLACE_IN_LIST.search(text):
        word = match["n"] or match["n2"] or match["n3"] or match["n4"]
        if word.isdigit():
            position = int(word) - 1
        else:
            position = _ORDINALS.get(word, _NUMBERS.get(word, 0))
        dish = _pick(shown, position)
        return (match[0].strip(" ,.!?"), dish) if dish else None
    if len(shown) > 1:
        for words, figure in _COMPARED:
            if match := re.search(rf"\b(?:the )?{words}{_OF_THEM}", text):
                best = min(figure(dish) for dish in shown)
                fits = [dish for dish in shown if figure(dish) == best]
                if decide:
                    fits.sort(key=lambda dish: (-dish["rating"], dish["price"]))
                    return match[0].strip(" ,.!?"), fits[0]
                # A tie is not an answer.
                return (match[0].strip(" ,.!?"), fits[0]) if len(fits) == 1 else None
    if match := _OTHER_ONE.search(text):
        others = [dish for dish in shown if dish["id"] not in in_cart]
        if len(shown) == 2 and len(others) == 1:
            return match[0], others[0]
    return None
