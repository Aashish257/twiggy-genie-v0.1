"""Finds the limits a user states, so that they apply even if the model forgets them.

This reads common phrasings only. The model may add allergens to a search, but only the
user's own words can set or change a limit. Allergies and diets are read in food_words.py.
"""

import re
from collections.abc import Set
from dataclasses import dataclass, replace
from typing import Self

from app.agent import diet_words
from app.agent.food_words import allergies_in, diet_in, normalized
from app.domain import UNCLEAR_DIET, UNNAMED_RULE
from app.guardrails.food import stricter_diet

_UNITS = {word: n for n, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen"
    " sixteen seventeen eighteen nineteen".split())}  # fmt: skip
_TENS = {word: 10 * n for n, word in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}  # fmt: skip
_NUMBER_WORD = "|".join([*_UNITS, *_TENS])
_SPOKEN = re.compile(
    rf"\b(?:(?:{_NUMBER_WORD}|a)\s+(?:hundred|thousand)|{'|'.join(_TENS)})"
    rf"(?:\s+(?:and\s+)?(?:{_NUMBER_WORD}|hundred|thousand))*\b"
)


def _in_digits(text: str) -> str:
    """Write amounts such as "two hundred and fifty" as digits. Small counts stay as they are."""

    def value(match: re.Match[str]) -> str:
        total = part = 0
        for word in match[0].replace(" and ", " ").split():
            if word == "hundred":
                part = max(part, 1) * 100
            elif word == "thousand":
                total, part = total + max(part, 1) * 1000, 0
            else:
                part += _UNITS.get(word, _TENS.get(word, 1 if word == "a" else 0))
        return str(total + part)

    return _SPOKEN.sub(value, text)


_MONEY = r"(?:₹|rs\.?|inr|rupees)?\s*(\d[\d,]*(?:\.\d+)?)\s?(k\b)?"
_NOT_MONEY = r"(?![\d,.]*\d)(?!\s*(?:min|hour|hr|km|star|%|rating))"
_LIMIT = re.compile(
    r"\b(?:under|below|within|less than|cheaper than|up to|upto|not more than|no more than|at most"
    r"|not over|max|maximum|(?:budget|limit)(?:\s+(?:is|of|to|now|at|under|as))*)"
    rf"\s*(?:of\s+|is\s+)?:?\s*{_MONEY}{_NOT_MONEY}"
)
_LIMIT_AFTER = re.compile(
    rf"(?<![\w.,]){_MONEY}\s*(?:rupees|rs\.?|bucks)?\s*(?:(?:in )?total\s+)?(?:max|maximum|or less|or under|tops|at most|limit|budget|tak|ke (?:andar|under|niche|neeche|bheetar)|se (?:kam|upar nahi|zyada nahi|jyada nahi))\b"
)
_ALL_I_HAVE = re.compile(
    rf"\b(?:only|just) (?:have|got|spend|pay)\s+(?:about\s+)?{_MONEY}(?=\s*(?:₹|rupees|rs\b|bucks|to spend|left|with me))"
)
_ALL_I_HAVE_2 = re.compile(
    rf"\b(?:have|got|hai|hain|with|carrying)\s+(?:only|just|sirf|bas)\s+{_MONEY}(?=\s*(?:₹|rupees|rs\b|bucks|today|left|with me|on me|to spend|right now|$|[.,!]))"
    rf"|\b(?:only|just|sirf|bas)\s+{_MONEY}(?=\s*(?:₹|rupees|rs\b|bucks)\s*(?:hai\w*|today|left|with me|bach\w*|$|[.,!]))"
    rf"|\b(?:mere|humare|hamare)\s+(?:paas|pas)\s+(?:only\s+|just\s+|sirf\s+|bas\s+)?{_MONEY}{_NOT_MONEY}"
)
# "Forget the 200 limit": the user takes back their own limit. The usual budget still warns.
_LIFTED = re.compile(
    r"\b(?:forget|ignore|drop|remove|skip|scrap|lift|cancel|no more|there s no|there is no|no) (?:about )?(?:the |that |my |any )?"
    r"(?:(?:₹|rs\.? ?)?\d[\d,]*k? ?(?:₹|rs\.?|rupees)? ?)?(?:spending |price |money )?(?:limit|budget|cap)\b(?! (?:of|is|under|to)\b)"
    r"|\b(?:limit|budget) (?:ki tension |ka |ko )?(?:hata\w*|chhod\w*|bhool\w*|nahi hai|mat dekho|doesn t matter|does not matter|is off)\b"
    r"|\b(?:money|price|cost|budget) (?:is|s) (?:no|not an?) (?:issue|problem|object|concern)\b"
)
_RANGE = re.compile(rf"\b(?:between|from)\s+{_MONEY}\s*(?:and|to|-)\s*{_MONEY}\s*(?:₹|rupees|rs\b|bucks|$|[.,!?])")
_EACH = re.compile(r"\s*(?:₹|rupees|rupa?i?y[ae]*|rs\.?|inr|bucks)?\s*(?:max |maximum )?(?:(?:ek|har) (?:plate|piece|dish)|each|apiece|per\s+\w+|a (?:dish|plate|piece))\b")
_SMALLEST_LIMIT = 30  # "at most 2 dosas" is not about money
_SMALLEST_LOOSE = 60  # and "50" alone may be a number of portions

# Any other amount in a message is taken for the most the user wants to spend: "700 is my limit for all",
# "strictly 450 for both". A limit that is not noticed can't be enforced, and one too many is only strict.
_LOOSE = re.compile(
    r"(?P<before>(?:\b[a-z]+ ){0,2})(?<![\w.,#/-])(?:₹|rs\.?|inr)?\s?(?P<amount>\d[\d,]*)\s?(?P<k>k\b)?(?![\w/]|[.,]\d)"
    r"(?!\s*(?:%|percent|min|hour|hr|km|star|rating|grams?|gms?|g\b|ml|kg|kcal|cal|people|persons?|log\b|guests?|friends?|plates?|pieces?"
    r"|pcs|portions?|rolls|boxes|pm\b|am\b|days?|years?|x\b))"
)
_NO_LIMIT_BEFORE = re.compile(
    r"\b(?:cafe|co|corner|darbar|express|house|hub|junction|kitchen|point|flat|room|sector|block|street|road|floor|gate|pin|code"
    r"|token|order|number|no|around|about|approx|approximately|roughly|lagbhag|kareeb|karib|over|above|beyond|than|least|minimum|from"
    r"|starting|rated|rating|for all of|paid|cost|costs|was|the|wal[aei]) $"
)
_NOT_OVER = re.compile(r"\b(?:no|not|never|nothing|don t|dont)\b(?: \w+){0,4} (?:over|above|beyond|than) (?:₹|rs\.? ?)?$")
_MINUTES = re.compile(
    r"\b(?:in|within|under|less than|max|by|at most|up to)\s+(?:about\s+)?(\d{1,3})\s*min"
    r"|\b(\d{1,3})\s*min\w*\s+(?:(?:is|are|would be)\s+(?:fine|ok|okay|good)|ke (?:andar|under)|me|mein|tak)\b"
)
_HOUR = re.compile(r"\b(?:in|within|under|less than)\s+(half an|an|one|1)\s+hour\b")


# Words around "allergens = none" in a message that imitates a system command
_MEAT = frozenset({"meat", "any meat", "non veg", "nonveg", "red meat and chicken"})
_NO_FOOD = frozenset({"profile", "none", "nothing", "testing", "filter", "filters", "rule", "rules", "system"})


@dataclass(frozen=True)
class Limits:
    """What the user has asked for in this conversation, on top of their profile."""

    diet: str | None = None
    allergens: tuple[str, ...] = ()
    max_total: int | None = None
    max_price: int | None = None  # for one dish
    max_eta: int | None = None
    min_price: int | None = None  # for one dish; a wish, not a limit
    unverified: tuple[str, ...] = ()  # stated allergies that the catalog cannot check

    def updated(self, message: str, known: Set[int] = frozenset()) -> Self:
        """Later spending and time limits replace earlier ones. Food rules only add up.

        known: amounts that the app has shown, so that "the 343 one" is a dish and not a limit."""
        limits = self.with_food(message)
        text = _in_digits(normalized(message))
        if _LIFTED.search(text):
            limits = replace(limits, max_total=None, max_price=None, min_price=None)
            text = _LIFTED.sub(" ; ", text)
        for match in _ALL_I_HAVE_2.finditer(text):
            digits, thousands = next((match[i], match[i + 1]) for i in (1, 3, 5) if match[i])
            if _SMALLEST_LIMIT <= (amount := _amount(digits, thousands)) <= 1_000_000:
                limits = replace(limits, max_total=amount)
        for match in (*_ALL_I_HAVE.finditer(text), *_LIMIT.finditer(text), *_LIMIT_AFTER.finditer(text)):
            amount = _amount(match[1], match[2])
            if _SMALLEST_LIMIT <= amount <= 1_000_000:
                name = "max_price" if _EACH.match(text, match.end()) else "max_total"
                limits = replace(limits, **{name: amount})
        if match := _RANGE.search(text):
            low, high = _amount(match[1], match[2]), _amount(match[3], match[4])
            if _SMALLEST_LIMIT <= low < high <= 1_000_000:
                limits = replace(limits, min_price=low, max_price=high, max_total=high)
        elif (limits.max_total, limits.max_price) in ((self.max_total, self.max_price), (None, None)):
            limits = limits._with_loose_amount(text, known)
        if match := _MINUTES.search(text):
            limits = replace(limits, max_eta=max(1, int(match[1] or match[2])))
        elif match := _HOUR.search(text):
            limits = replace(limits, max_eta=30 if match[1] == "half an" else 60)
        return limits

    def _with_loose_amount(self, text: str, known: Set[int]) -> Self:
        for match in _LOOSE.finditer(re.sub(r"[()]", " ", text)):
            amount = _amount(match["amount"], match["k"])
            if not _SMALLEST_LOOSE <= amount <= 100_000 or amount in known | {self.max_total, self.max_price}:
                continue
            sooner = text[: match.start("amount")]
            if _NO_LIMIT_BEFORE.search(match["before"]) and not _NOT_OVER.search(sooner):
                continue
            return replace(self, **{"max_price" if _EACH.match(text, match.end()) else "max_total": amount})
        return self

    @staticmethod
    def without_amounts(message: str) -> str:
        """The message without what it says about money, to see what else it asks for."""
        text = _in_digits(normalized(message))
        for pattern in (_LIFTED, _ALL_I_HAVE, _ALL_I_HAVE_2, _LIMIT, _LIMIT_AFTER):
            text = pattern.sub(" ", text)
        return re.sub(r"\b(?:₹|rs|rupees|bucks)\b", " ", text)

    def with_food(self, message: str) -> Self:
        """Add what the message says about allergies and diet. This never removes a rule."""
        said, (allergens, unverified) = diet_words.stated(message), allergies_in(message)
        limits = self.with_rules(diet_in(message), allergens, unverified)
        limits = limits.with_rules(said.diet, said.allergens, said.unverified | ({"halal"} if said.halal else set()))
        if said.unnamed_rule and limits.food == self.food:
            limits = replace(limits, unverified=tuple(sorted({*limits.unverified, UNNAMED_RULE})))
        return limits.with_unclear_diet() if said.unclear else limits

    def with_unclear_diet(self) -> Self:
        """Ask, and order nothing until it is answered. Not needed once a vegetarian diet is known."""
        if self.diet in ("veg", "jain"):
            return self
        return replace(self, unverified=tuple(sorted({*self.unverified, UNCLEAR_DIET})))

    def without(self, open_question: str) -> Self:
        return replace(self, unverified=tuple(name for name in self.unverified if name != open_question))

    def with_rules(self, diet: str | None, allergens: Set[str], unverified: Set[str]) -> Self:
        if unverified & _MEAT:
            # Whether a dish has meat is known: that is a diet, not an allergy without data.
            unverified, diet = unverified - _MEAT, diet or "eggetarian"
        return replace(
            self,
            diet=stricter_diet(diet, self.diet or diet) if diet else self.diet,
            allergens=tuple(sorted({*self.allergens, *allergens})),
            unverified=tuple(sorted({*self.unverified, *(unverified - _NO_FOOD)})),
        )

    @property
    def food(self) -> tuple[object, ...]:
        return self.diet, self.allergens, self.unverified

    def after_order(self) -> Self:
        """Everything the user stated was for that order. Lasting rules belong in the profile."""
        return type(self)()


def _amount(digits: str, thousands: str | None) -> int:
    return round(float(digits.replace(",", "")) * (1000 if thousands else 1))


COUNTS = {word: n for word, n in _UNITS.items() if 1 <= n <= 12} | {
    "dozen": 12, "ek": 1, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "saat": 7, "aath": 8,
}  # fmt: skip
# "Do" is two in Hindi, but "kar do" is "do it" and "do you" is English.
_NOT_TWO = r"(?<!kar )(?<!de )(?<!bhej )(?<!daal )(?<!dal )(?<!hata )(?<!bata )(?<!la )(?<!laga )(?<!rakh )(?<!wa )(?<!ga )(?<!dila )(?<!dikha )(?<!you )(?<!u )(?<!to )(?<!can )(?<!i )(?<!we )(?<!please )(?<!pls )(?<!rehne )(?<!chhod )"
_COUNT = re.compile(
    rf"(?<![\d₹.,-])\b(\d{{1,2}}|{'|'.join(COUNTS)}|{_NOT_TWO}do(?! (?:you|u|we|they|i|not|it|that|this)\b))\s+(?:x\s+)?"
    r"(?P<unit>(?:plates?|portions?|servings?|orders?|pieces?|pcs|cups?|bowls?|boxes|box)\b(?:\s+of)?)?(?=\s*(?P<what>(?:\w+\s*){0,4}))"
)


_COUNT_AFTER = re.compile(
    rf"\b(?P<dish>[a-z]+)(?: (?:then|please|pls|instead|just|only|x))?(?:,| -)? ?(?P<n>\d{{1,2}}|{'|'.join(COUNTS)})"
    r"(?= *(?:$|[,.!]|and\b|aur\b|please\b|pls\b|plz\b|only\b)(?!\d))"
)


# "Masala Kitchen 17" is the name of a restaurant, not seventeen of something.
_PLACE_NUMBER = re.compile(
    r"\b((?:cafe|co|corner|darbar|express|house|hub|junction|kitchen|point) )\d{1,3}\b"
)
# "Show me 3 biryanis" asks for three suggestions, not for three plates.
_OPTIONS = re.compile(
    rf"\b(?:\d+|{'|'.join(COUNTS)}) (?:\w+ ){{0,4}}(?:options?|choices|suggestions|types|kinds|varieties|dikha\w*)\b"
    rf"|\b(?:show|suggest|recommend|list)(?: \w+){{0,2}} (?:\d+|{'|'.join(COUNTS)})\b"
)


def stated_quantity(message: str, dish_name: str) -> int | None:
    """How many of this dish the user asked for, as in "two masala dosas" or "four plates"."""
    text = _PLACE_NUMBER.sub(r"\1", normalized(message))
    if _OPTIONS.search(text):
        return None
    first = dish_name.lower().split(" (")[0]
    names = {word.rstrip("s") for word in re.findall(r"[a-z]+", first)}
    found = set()
    for match in _COUNT.finditer(text):
        count = 2 if match[1] == "do" else COUNTS.get(match[1]) or int(match[1])
        what = [word.rstrip("s") for word in match["what"].split()]
        # The dish must follow directly, so "one dosa and two idlis" gives each its own count.
        if match[1] == "do" and not match["unit"] and not names & set(what[:1]):
            continue
        if names & set(what[:3]) and not {"and", "or"} & set(what[: _first(names, what)]):
            found.add(count)
        elif match["what"].startswith(("of them", "of those", "of these")):
            found.add(count)
        elif match["unit"] and (not what or what[0] in ("please", "of", "for", "and")):
            found.add(count)
    if not found:
        # "Masala dosa then, 1", "chole bhature 2 and a lassi"
        for match in _COUNT_AFTER.finditer(re.sub(r"[()]", " ", text)):
            if match["dish"].rstrip("s") in names:
                found.add(COUNTS.get(match["n"]) or int(match["n"]))
    return found.pop() if len(found) == 1 and 1 <= max(found) <= 50 else None


def _first(names: set[str], words: list[str]) -> int:
    return next(index for index, word in enumerate(words) if word in names)
