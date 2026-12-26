"""Why something is not available, in the app's own words.

The model only guesses at reasons, and guesses sound just like facts. So the app finds the reason in
the catalog, says it, and leaves out what the model says about it.
"""

import re
from collections.abc import Awaitable, Callable, Set
from typing import Any

from app.agent.food_words import labels, words_in
from app.domain import ALLERGENS
from app.services.catalog import matches_words, search_words

# A search with these arguments, or None if it could not be done
Search = Callable[[dict[str, Any]], Awaitable[dict[str, Any] | None]]

_DIETS = {"veg": "vegetarian", "jain": "Jain", "eggetarian": "eggetarian"}

_NOT_THERE = re.compile(
    r"\b(?:is|are|was|were)(?:n't|n’t| not) (?:\w+ )?(?:available|possible|offered|sold|listed|found|served)"
    r"|\b(?:unavailable|sold out|out of stock)\b|\b(?:can(?:not|'t|’t| not)|couldn['’]t|could not|didn['’]t|did not|unable to|don['’]t|do not)"
    r" (?:\w+ )?(?:add|order|offer|find|see|have|deliver|locate|get)\b"
    r"|^\W*no\b[^.!?\n]{0,50}\b(?:under|below|within)\b"
    r"|\b(?:no|none|nothing)\b[^.!?\n]{0,60}\b(?:available|found|match\w*|deliver\w*|within|right now|nearby)\b"
    r"|\bfound (?:no|nothing|none)\b|\bthere (?:is|are) (?:no|none)\b",
    re.IGNORECASE,
)
# The model talking about how it was set up, which means nothing to the user
_INTERNAL = re.compile(
    r"\b(?:(?:as per|per|following|according to|based on) (?:the|my|your) (?:instructions?|rules|guidelines|prompt)"
    r"|my (?:instructions|guidelines|prompt|programming)|system prompt|app check|tool (?:result|call)s?"
    r"|only (?:allowed|supposed) to (?:list|name|show))\b",
    re.IGNORECASE,
)
_BLAMES = re.compile(r"\b(?:because|since|as it|due to|contains?|listed with|allerg\w*)\b", re.IGNORECASE)
_WILL_DO = re.compile(
    r"\b(?:i(?:'|’)ll|i will|let me|i(?:'|’)m going to|i am going to)\s+(?:now |just |go ahead and |quickly )?"
    r"(?:add|put|remove|swap|replace|search|look|find|check|update|change)\b",
    re.IGNORECASE,
)


def speaks_of_absence(sentence: str) -> bool:
    return _NOT_THERE.search(sentence) is not None


def speaks_of_itself(sentence: str) -> bool:
    return _INTERNAL.search(sentence) is not None


def only_promises(text: str) -> bool:
    """ "I'll add it to your cart", although nothing was done. An offer or a condition is fine."""
    return any(
        _WILL_DO.search(sentence) and not re.search(r"\?\s*$|\bif\b|\bonce\b|\bwhen\b", sentence)
        for sentence in re.split(r"(?<=[.!?])\s+|\n", text)
    )


def blames_wrong_allergen(sentence: str, avoid: Set[str]) -> bool:
    """ "I can't add it because it is listed with soy", when nobody has to avoid soy."""
    reason = _BLAMES.split(sentence, maxsplit=1)
    named = words_in(reason[-1].lower()) if len(reason) > 1 else set()
    return bool(named) and not named & avoid and speaks_of_absence(sentence)


def quoted(wanted: object, message: str, asked: list[str] | None = None) -> str:
    """The search words, but only if they are the user's own, from now or earlier."""
    said = set(search_words(message))
    words = search_words(str(wanted or ""))
    if words and not set(words) <= said and asked and set(words) <= set(search_words(asked[-1])):
        return f'"{asked[-1]}"'  # "Would 500 be enough?" is still about the same dish.
    own = bool(words) and (set(words) <= said or str(wanted) in (asked or []))
    return f'"{wanted}"' if own else "that"


def rules_text(diet: str | None, allergens: Set[str]) -> str:
    parts = [_DIETS[diet]] if diet in _DIETS else []
    if allergens:
        parts.append(f"no {labels(set(allergens)).replace(' and ', ' or ')}")
    return ", ".join(parts)


def conflicts_text(because: list[str]) -> str:
    """ "it is listed with tree nuts, or not vegetarian", from what the catalog search reports."""
    allergens = {name for name in because if name in ALLERGENS}
    diets = [f"not {_DIETS[name]}" for name in because if name in _DIETS]
    listed = [f"listed with {labels(allergens).replace(' and ', ' or ')}"] if allergens else []
    return "it is " + " or ".join([*listed, *diets])


def found_anywhere(result: dict[str, Any] | None) -> bool:
    """Whether the widest search failed or found something, so "nobody sells it" can't be said."""
    return result is None or bool(result["items"] or result["hidden_by_diet_or_allergens"])


def not_sold_here(what: str, city: str, elsewhere: bool) -> str:
    """The dishes differ from city to city, and only the profile says which city counts."""
    text = f"{what} is not available in {city}: no restaurant that delivers to you sells it."
    return text + " Restaurants in other cities do. Your city is on the Profile page." * elsewhere


async def why_nothing_found(
    search: Search,
    arguments: dict[str, Any],
    hidden: bool,
    wanted: str,
    because: list[str],
    city: str,
    elsewhere: bool,
) -> str:
    """The reason that no dish matched, checked against the catalog. wanted is already quoted.
    elsewhere: some restaurant in the catalog sells it, whatever its city."""
    if hidden:
        return f"What I found for {wanted} conflicts with your diet or allergies: {conflicts_text(because)}."
    if wanted == "that" and arguments.get("cuisine") and not arguments.get("query"):
        kind = str(arguments["cuisine"])
        wanted = "dessert" if kind == "Desserts" else f"{kind} food"
    subject = "That" if wanted == "that" else wanted[0].upper() + wanted[1:]
    limited = {"max_price", "max_eta"} & arguments.keys()
    words = {"max_price": "₹{} a dish", "max_eta": "{} minutes"}
    within = " and ".join(words[key].format(arguments[key]) for key in sorted(limited))
    if limited:
        by = "price" if "max_price" in limited else "eta"
        wider = {key: value for key, value in arguments.items() if key not in limited}
        found = await search(wider | {"sort": by, "limit": 1, "dishes_per_restaurant": 1})
        if found and found["items"]:
            dish = found["items"][0]["dishes"][0]
            text = f"{subject} is not available within {within}."
            if limited == {"max_price"}:
                text += f" The lowest price for it is ₹{dish['price']}."
            elif limited == {"max_eta"} and dish["eta_minutes"]:
                text += f" The fastest one takes about {dish['eta_minutes']} minutes."
            return text
    loose = {
        key: value
        for key, value in arguments.items()
        if key in ("query", "cuisine", "diet", "exclude_allergens")
    }
    found = await search(loose | {"include_closed": True, "limit": 5, "dishes_per_restaurant": 1})
    if found and found["items"] and not any(item["restaurant"]["is_open"] for item in found["items"]):
        name = found["items"][0]["restaurant"]["name"]
        if matches_words(search_words(str(arguments.get("query", ""))), name) and len(found["items"]) == 1:
            return f"{name} is closed right now, so it is not available."
        names = sorted({item["restaurant"]["name"] for item in found["items"]})
        if len(names) <= 2 and wanted != "that":
            who = " and ".join(names)
            return (
                f"{who} {'sells' if len(names) == 1 else 'sell'} {wanted}, but {'is' if len(names) == 1 else 'are'} "
                "closed right now. No other restaurant that delivers to you sells it."
            )
        return f"The restaurants that have {wanted} are closed right now, so it is not available."
    if found and found["items"] and within:
        return f"{subject} is not available within {within}."
    if found and found["items"]:
        return f"{subject} is not available with everything you asked for."
    if arguments.get("query") and arguments.get("cuisine"):
        # Sold, only not under the cuisine that the model searched in.
        other = await search({key: value for key, value in loose.items() if key != "cuisine"} | {"limit": 1})
        if found_anywhere(other):
            return f"{subject} is not listed as {arguments['cuisine']} food, but I can look for it by its name."
    if wanted != "that" and not found_anywhere(found):
        return not_sold_here(subject, city, elsewhere)
    return f"{subject} is not available for delivery to you right now."


def why_refused(
    name: str, reasons: list[str], allergens: Set[str], diet: str | None, max_total: int | None
) -> str:
    """Why a dish could not be put in the cart, or "" if there is nothing to add."""
    if "contains_allergen" in reasons:
        return f"I can't add {name}: it is listed with {labels(set(allergens))}, which you want to avoid."
    if "conflicts_with_diet" in reasons:
        kind = _DIETS.get(diet or "", "")
        return f"I can't add {name}: it is not {kind}." if kind else ""
    if "over_request_limit" in reasons and max_total:
        return f"I can't add {name}: the total would be over your ₹{max_total} limit."
    if "restaurant_closed" in reasons:
        return f"I can't add {name}: the restaurant is closed right now."
    if "outside_delivery_area" in reasons:
        return f"I can't add {name}: the restaurant does not deliver to you."
    return ""
