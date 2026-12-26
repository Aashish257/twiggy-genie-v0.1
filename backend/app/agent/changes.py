"""Changes to the cart that a small model often gets wrong, read from the user's own words.

"Make one of those a dosa", "keep only the chaat", "make it 4" and "put that back" need counting
and memory, not language. genie.py carries them out, and the user still sees and confirms the
result. Anything that does not fit exactly is left to the model.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.agent.food_words import normalized
from app.agent.limits import COUNTS
from app.services.catalog import search_words

_NUMBER = rf"\d{{1,2}}|half|{'|'.join(sorted(COUNTS, key=len, reverse=True))}|do"
_UNIT = r"(?:(?:plates?|pieces?|pcs|portions?|cups?|bowls?) (?:of )?)?"
_PART_BECOMES = re.compile(
    rf"\b(?:make|change|turn|swap|switch|replace|convert) (?:just |only )?(?P<n>{_NUMBER}) {_UNIT}"
    r"(?:of (?:those|them|these|it|the(?: \w+){1,4}?)|(?P<dish>\w+(?: \w+){0,3}?)(?= (?:to|into|with|for|an?)\b)) (?:to |into |with |for |by |be )?(?:an? |the )?(?P<new>\w+)"
)
_FEWER = re.compile(
    rf"\b(?P<n>{_NUMBER}) {_UNIT}(?P<dish>\w+(?: \w+){{0,3}}?) (?:kam|less|fewer|hata\w*|nikal\w*)\b"
    rf"|\b(?:remove|cancel|drop|take (?:off|out|away)|minus) (?P<n2>{_NUMBER}) {_UNIT}(?:of (?:the |those |them )?)?(?P<dish2>\w+)"
)
# "One less", "ek kam kar do": of the only dish
_ONE_LESS = re.compile(rf"\b(?P<n>{_NUMBER}) (?:plates? |pieces? )?(?:kam|less|fewer|hata do)\b(?! than)")
_KEEPS = re.compile(r"\b(?:keep|rakh\w*)\b")
_ONLY = re.compile(r"\b(?:only|just|sirf|bas)\b")
_MAKE_IT = re.compile(
    rf"\b(?:make (?:it|that|them)|change (?:it|that) to|set (?:it|that) to) (?P<n>{_NUMBER})\b"
    r"(?! (?:of|min\w*|rs|rupees|hundred|thousand|and|with|or)\b)"
    rf"|\b(?P<n2>{_NUMBER}) (?:plates? |pieces? )?(?:kar (?:do|dijiye|dena|de)|kardo|krdo|karo)\b"
)
_NEW_LIMIT = re.compile(r"^(?:\w+ ){0,5}?(?:budget|limit)\b(?: \w+){0,3}? \d{3,6}(?: (?:rs|rupees|rupaye))?(?: (?:now|total|max))? and (?=make|change|set)")
_AND_MORE = re.compile(r"\b(?:add|and|aur|plus|also|with|then|kam|less|remove|one of|each)\b")
_PUTS_BACK = re.compile(
    r"\b(?:put|bring|get|add) (?:that|it|this|them|the \w+(?: \w+){0,3}?) back\b|\b(?:go|went|switch|change) back to\b|\bundo\b"
    r"|\b(?:pe?hl[ae] wal\w+|purana wal\w+) (?:hi |wapas )?(?:rakh|kar|la|daal|de|theek|sahi|accha|acha)\w*\b|\bwapas (?:rakh|daal|la)\w*\b"
    r"|\bsame [\w ]{0,30}?as before\b"
)


_AROUND = re.compile(
    rf"\b(?:\d+|{'|'.join(sorted(COUNTS, key=len, reverse=True))}|an?|the|some|i|we|want|need|would|like|get|give|me|us|have|order|please|pls|plz|plates?"
    r"|pieces?|portions?|pcs|of|x|each|from|same|place|restaurant|outlet|hi|hey|hello|can|you|ll|d|ek ek|chahiye|bhejo|do|mangwa|kar|de|dedo|for"
    r"|dinner|lunch|tonight|today|now|both|together|also|s|let|to|total|max|under|below|within|rs|rupees|budget)\b|₹"
)


def _count(word: str, of: int) -> int:
    if word == "half":
        return of // 2
    return int(word) if word.isdigit() else 2 if word == "do" else COUNTS[word]


def _text(message: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", normalized(message)).split())


@dataclass(frozen=True)
class Part:
    """Some portions of the only dish in the cart go away, perhaps for another dish."""

    fewer: int
    swapped: bool  # another dish has to take their place, or nothing may change


def part_of(message: str, name: str, quantity: int) -> Part | None:
    """ "Make one of those a dosa" when two are in the cart. name is the dish that is there."""
    text, held = _text(message), set(search_words(name.split(" (")[0]))
    if match := _PART_BECOMES.search(text):
        if match["dish"] and not held & set(search_words(match["dish"])):
            return None
        fewer = _count(match["n"], quantity)
        return Part(fewer, True) if 0 < fewer < quantity else None
    if match := _FEWER.search(text) or _ONE_LESS.search(text):
        dish = match.groupdict().get("dish") or match.groupdict().get("dish2")
        if dish and not held & set(search_words(dish)):
            return None
        fewer = _count(match["n"] or match["n2"] if dish else match["n"], quantity)
        return Part(fewer, False) if 0 < fewer < quantity else None
    return None


def asked_together(message: str) -> list[str]:
    """The dishes of "an egg biryani, 2 dosas and a lassi", as far as the words show it."""
    first = re.split(r"\s[-–:]\s|[?!.](?:\s|$)", normalized(message))
    parts = [part for text in first[:2] for part in re.split(r",|/|\+|&|\b(?:and|or|aur|ya|vs|n|with)\b", text)]
    cleaned = (_AROUND.sub(" ", part).split() for part in parts)
    return [" ".join(words) for words in cleaned if 1 <= len(words) <= 4]


_JUST_SO_MANY = re.compile(
    rf"\b(?:{_NUMBER}) (?:hi|only)\b|\b(?:only|just|sirf|bas) (?:{_NUMBER})\b"
)


def only_a_count(message: str) -> bool:
    return _JUST_SO_MANY.search(_text(message)) is not None


def with_two(message: str, dishes: Sequence[str]) -> str:
    """Write the Hindi "do" as 2 where it is a number: the model reads it as the English word."""
    words = {word for name in dishes for word in search_words(name)}

    def two(match: re.Match[str]) -> str:
        after = search_words(match["next"])
        return f"2 {match['next']}" if after and (after[0] in words or after[0] in _AFTER_TWO) else match[0]

    return _DO.sub(two, message)


_DO = re.compile(r"(?i)(?<!kar )(?<!bhej )(?<!hata )(?<!daal )(?<!dal )(?<!bana )(?<!laga )\bdo (?P<next>\w+)")
_AFTER_TWO = {"hi", "plate", "kam", "aur", "log", "cup", "piece", "pc"}


def kept_only(message: str, names: Sequence[str]) -> list[int] | None:
    """Which dishes of a full cart stay, for "keep only the chaat"."""
    text = _text(message)
    if len(names) < 2 or not (_KEEPS.search(text) and _ONLY.search(text)):
        return None
    if _JUST_SO_MANY.search(text):
        return None  # "Rice do hi" is about how many, and says nothing about the other dishes.
    # Only what follows "keep only" counts: "too much salad, keep only the chaat".
    after = text[min(_KEEPS.search(text).start(), _ONLY.search(text).start()) :]
    said = set(search_words(after))
    words = [set(search_words(name.split(" (")[0])) for name in names]
    own = [mine - set().union(*(w for w in words if w is not mine)) for mine in words]
    kept = [index for index, mine in enumerate(own) if mine & said]
    return kept if 0 < len(kept) < len(names) else None


_COUNT_ALONE = re.compile(
    rf"(?:(?:just|only|bas|sirf|ok|okay|no|actually) )*(?P<n>(?!half){_NUMBER})(?: (?:only|hi|bas|please|pls|plates?|pieces?|portions?))*"
)


def new_quantity(message: str) -> int | None:
    """ "Make it 4", if the message asks for no other change."""
    text = _text(message)
    if alone := _COUNT_ALONE.fullmatch(text):
        return 0 < _count(alone["n"], 0) <= 50 and _count(alone["n"], 0) or None
    text = _NEW_LIMIT.sub("", text)  # "Raise my budget to 3000 and make it three"
    match = _MAKE_IT.search(text)
    if match and len({_count(word, 0) for word in re.findall(rf"\b(?:\d{{1,2}}|{'|'.join(COUNTS)})\b", text)}) > 1:
        return None  # "Make it 12... just kidding, 2"
    if not match or _AND_MORE.search(text):
        return None
    word = match["n"] or match["n2"]
    count = 0 if word == "half" else _count(word, 0)
    return count if 1 <= count <= 50 else None


_MORE_OF_IT = re.compile(
    rf"(?:please |ok |okay |yes )?(?:(?:add|get|give me|i want|i ll have) )?(?:(?P<n>(?!half){_NUMBER}) more|another(?: one)?)"
    r"(?: (?:plates?|pieces?|portions?))?(?: of (?:it|that|this|the same|those|them))?(?: please| pls)?"
)
_TAKES_IT_OUT = re.compile(
    r"(?:please |ok |okay |no )?(?:(?:remove|delete) (?:it|that|this)|take (?:it|that|this) (?:out|off|away))"
    r"(?: (?:from|of) (?:my |the )?(?:cart|basket|order))?(?: please| pls)?"
)


def more_of_it(message: str) -> int | None:
    """ "Add one more", if the message says nothing else. It means the only dish in the cart."""
    match = _MORE_OF_IT.fullmatch(_text(message))
    return (_count(match["n"], 0) if match["n"] else 1) if match else None


def takes_it_out(message: str) -> bool:
    return _TAKES_IT_OUT.fullmatch(_text(message)) is not None


def puts_back(message: str) -> bool:
    return _PUTS_BACK.search(_text(message)) is not None
