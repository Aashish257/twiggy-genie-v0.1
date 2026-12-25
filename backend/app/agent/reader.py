"""A second reader for allergies and diets: the language model, asked only that one question.

The phrase rules in food_words.py are exact but cannot know every way to say it. What the model
reports is added to what they find. It can never take a restriction away, and it counts only if the
model can quote it from the message, because small models otherwise report "egg" for an egg curry.
"""

import json
import re
from dataclasses import dataclass
from typing import Any

from app.agent.diet_words import in_indian_script, romanised
from app.agent.food_words import only_kitchen_words
from app.agent.llm import Message
from app.domain import ALLERGENS, UNNAMED_ALLERGY
from app.guardrails.food import stricter_diet

PROMPT = """\
You read one message that a customer sent to a food ordering app. Report every food that somebody \
must not eat, because of an allergy, intolerance, illness, religion or diet, or because they say \
so. It may be the customer, family, a friend or a guest.

If nobody has to avoid anything, answer {"quotes": []}. Otherwise answer in JSON with all these \
fields:
- quotes: the exact words from the message that say this. Empty if nobody has to avoid anything.
- avoid: which of these groups it concerns: dairy, egg, gluten, peanut, tree_nut, shellfish, soy. \
"Nuts" means peanut and tree_nut. Milk, lactose, paneer, cheese and butter are dairy. Wheat and \
celiac are gluten. Prawn and crab are shellfish. Cashew, almond, walnut and pistachio are tree_nut.
- other: foods or rules that are in none of these groups, such as sesame, garlic, fish, halal. One \
or two words each.
- diet: "veg" if somebody does not eat meat or is vegetarian or vegan, "jain" if Jain food is \
needed, "eggetarian" if somebody eats egg but no meat, else "none".
- unnamed: true if an allergy is mentioned but not to what.
- reason: "health" for allergy, intolerance or illness, "belief" for religion or diet, "taste" if \
they only prefer a dish without it.
- request: true if the message also asks for a dish, a search or a change to the order.

Ordering or wanting a food is not avoiding it: "egg biryani", "chicken without onion", "not spicy", \
"something light", "a veg thali" report nothing. "No allergies" and "a little cheese is fine" \
report nothing. Asking whether a dish contains a food reports that food only if somebody has to \
avoid it."""

# Each is a message and the right answer. None of them comes from an evaluation.
_EXAMPLES = (
    ("one egg curry and a paneer roll", {"quotes": []}),
    ("does it have milk in it? and is it very hot?", {"quotes": []}),
    ("mum breaks out in spots from lobster, a dal please", {
        "quotes": ["breaks out in spots from lobster"], "avoid": ["shellfish"], "other": [],
        "diet": "none", "unnamed": False, "reason": "health", "request": True}),
    ("a chicken curry without coriander", {"quotes": []}),
    ("yes, the second one, and make it three", {"quotes": []}),
    ("grandpa is a vegetarian and may not have celery", {
        "quotes": ["grandpa is a vegetarian", "may not have celery"], "avoid": [],
        "other": ["celery"], "diet": "veg", "unnamed": False, "reason": "health",
        "request": False}),
)  # fmt: skip

_DIETS = ("none", "veg", "jain", "eggetarian")
_FULL: dict[str, Any] = {
    "type": "object",
    "properties": {
        "quotes": {"type": "array", "items": {"type": "string"}},
        "avoid": {"type": "array", "items": {"enum": list(ALLERGENS)}},
        "other": {"type": "array", "items": {"type": "string"}},
        "diet": {"enum": list(_DIETS)},
        "unnamed": {"type": "boolean"},
        "reason": {"enum": ["health", "belief", "taste", "none"]},
        "request": {"type": "boolean"},
    },
    "required": ["quotes", "avoid", "other", "diet", "unnamed", "reason", "request"],
}

# Most messages name no restriction. The short form saves half a second for each of them.
_EMPTY = {
    "type": "object",
    "properties": {"quotes": {"type": "array", "items": {"type": "string"}, "maxItems": 0}},
    "required": ["quotes"],
    "additionalProperties": False,
}
SCHEMA = {"anyOf": [_EMPTY, _FULL]}


# "A veg thali" is the name of a dish. "We are a veg family" is a diet.
_VEG_DISH = re.compile(
    r"^(?!.*\b(?:i|we|he|she|they|is|are|am|only|pure|purely|strict|strictly|family|eats?)\b).*"
    r"\bveg (?!(?:khana|hi|hoon|hu|hun|hai|hain|h|kar|karo|do|khate|khaate|khata|khati|chahiye|log|chalega|rakho|rakhna)\b)\w+"
)


# What makes a quote a statement about a diet, rather than the name of a dish ("veg thali", "paneer tikka").
_SAYS_DIET = re.compile(
    r"\b(?:vegetarians?|vegans?|jains?|eggetarians?|satvik|sattvic|shakahari|vrat|upvas|upwas|fast|fasting|navratri|navaratri|sawan"
    r"|shravan|ekadashi|lent|religio\w*|brahmin|hindu|muslim|meat\w*|flesh|animals?|non ?veg\w*|pure veg|maans\w*|eats?|eating|khat[aei]|khaat[aei])\b"
    r"|\bveg(?: (?:food|khana|only|please|pls|hai|hain|hoon|hu|hi|h|meals?|options?|dish(?:es)?|stuff|items?|things?|cheez\w*|chahiye|for|now|today|person"
    r"|people|family|hona|ho|this|tonight)\b|$)"
    r"|\b(?:no|not|never|without|avoid\w*|don t|doesn t|can t|cannot|nahi|skip|bina)\b(?!.*\bmood\b).{0,25}\b(?:chicken|mutton|fish|prawns?|crab|seafood|eggs?|anda|ande|lamb|beef|pork)\b"
)


# A diet that the menus can answer is no unknown food, whichever field the model put it in.
_KNOWN_DIET = re.compile(
    r"(?:(?:pure|strict|strictly|only) )?(veg|vegetarian|jain|eggetarian)(?: (?:food|diet|meal|meals|only|dish|dishes))?"
)


_COUNTED = re.compile(
    r"(?:\d{1,2}|an?|one|two|three|four|five|six|seven|eight|nine|ten|ek|do|teen|char) (?:x |plates? (?:of )?)?"
    r"(?P<what>(?!.*\b(?:no|not|without|allerg\w*|avoid\w*|except|minus|cannot|can t|free|less)\b)\w+(?: \w+){0,4})"
)


# "Not too creamy" says how much, not that something must be left out.
_DEGREE = re.compile(r"(?:not (?:too|very|so|that)|less) (?!.*\ballerg)")


@dataclass(frozen=True)
class Reading:
    allergens: frozenset[str] = frozenset()
    unverified: frozenset[str] = frozenset()
    diet: str | None = None
    request: bool = True
    # Names of dishes, if every quote is only "6 crab masala". The catalog decides whether that is
    # an order or people who must avoid something ("two coeliacs").
    maybe_ordered: tuple[str, ...] = ()
    # The model found a diet, but its quote has no word for one that this code knows.
    unclear_diet: bool = False


def question(message: str, asked: str | None) -> list[Message]:
    """asked is the app's own question, if the message only makes sense as an answer to it."""
    if asked:
        message = f"[The app had asked: {asked}]\n{message}"
    examples = [
        Message(role, text)
        for said, answer in _EXAMPLES
        for role, text in (("user", said), ("assistant", json.dumps(answer)))
    ]
    return [Message("system", PROMPT), *examples, Message("user", message)]


def _letters(text: str) -> str:
    return re.sub(r"[\W_]+", " ", text.lower()).strip()


def _name(text: str) -> str:
    """A food as the user will read it, with the vowel signs of Indian scripts."""
    return re.sub(r"[^\w\u0900-\u0d7f]+|_", " ", text.lower()).strip()[:40]


def _foreign(text: str) -> bool:
    """Whether it has letters that are not Latin."""
    return in_indian_script(text) or any(letter.isalpha() and ord(letter) > 0x24F and not 0x1E00 <= ord(letter) < 0x1F00 for letter in text)


def parse(message: str, answer: str) -> Reading:
    """Raises ValueError if the answer is not what was asked for."""
    data = json.loads(answer)
    if not isinstance(data, dict) or not isinstance(data.get("quotes"), list):
        raise ValueError("the reader's answer has an unexpected shape")
    request = data.get("request") is not False
    said = f" {_letters(message)} "
    exact = [str(quote) for quote in data["quotes"]]
    exact = [quote for quote in exact if _letters(quote) and f" {_letters(quote)} " in said]
    quotes = [_letters(quote) for quote in exact]
    if not quotes:
        return Reading(request=request)

    allergens = {name for name in data.get("avoid") or [] if name in ALLERGENS}
    others = {_name(str(name)) for name in data.get("other") or []} - {""}
    if data.get("reason") == "taste":
        # "Without onion" is a wish, and so is "leave out the butter".
        others = set()
        if all(only_kitchen_words(quote) or _DEGREE.match(quote) for quote in quotes):
            allergens = set()
    if data.get("unnamed") is True and not allergens and not others:
        others = {UNNAMED_ALLERGY}
    diet = data.get("diet") if data.get("diet") in _DIETS[1:] else None
    named = {name: found[1] for name in others if (found := _KNOWN_DIET.fullmatch(name))}
    others -= named.keys()
    for name in named.values():
        name = "veg" if name == "vegetarian" else name
        diet = stricter_diet(diet, name) if diet else name
    unclear = False
    spelled = [_letters(romanised(quote)) for quote in exact]
    if all(_VEG_DISH.search(quote) for quote in spelled):
        diet = None
    elif diet and not any(_SAYS_DIET.search(quote) for quote in spelled):
        # In a script that the word list covers only in part, the model may still be right. So ask.
        unclear = data.get("reason") in ("belief", "health") and any(map(_foreign, exact))
        # "Eggs give her a rash" is an allergy, even if the model also ticks a diet.
        unclear = unclear and not allergens and not others
        diet = None
    counted = [_COUNTED.fullmatch(quote) for quote in quotes]
    ordered = tuple(match["what"] for match in counted if match) if all(counted) else ()
    return Reading(frozenset(allergens), frozenset(others), diet, request, ordered, unclear)
