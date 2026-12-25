"""What the user reads about allergens. Written by code from the catalog, never by the model.

A menu that lists no allergen is not proof that there is none, so nothing here calls a dish safe.
"""

from collections.abc import Iterable
from typing import Any

from app.agent.food_words import labels
from app.domain import ALLERGENS, UNCLEAR_DIET, UNNAMED_ALLERGY, UNNAMED_RULE
from app.guardrails.food import stricter_diet

CAUTION = (
    "This is only what the restaurants list. It doesn't cover traces, so for a serious allergy "
    "please check with the restaurant."
)
_DIETS = {"veg": "vegetarian", "jain": "Jain", "eggetarian": "eggetarian", "nonveg": "non-vegetarian"}


def contents(dish: dict[str, Any]) -> str:
    listed = dish["allergens"]
    return f"listed with {labels(listed)}" if listed else "no allergens listed"


def facts(dishes: Iterable[dict[str, Any]]) -> str:
    """One line for each different dish."""
    lines = dict.fromkeys(f"{dish['name']}: {contents(dish)}." for dish in dishes)
    return "\n".join([*lines, CAUTION])


def against(dishes: Iterable[dict[str, Any]], avoid: set[str]) -> str:
    """The direct answer to "can she have these?", as far as the menus go."""
    clash = {dish["name"]: {*dish["allergens"]} & avoid for dish in dishes}
    found = [f"{name} is listed with {labels(names)}" for name, names in clash.items() if names]
    if found:
        return f"{'; '.join(found)}, which you want to avoid."
    what = "Neither is" if len(clash) == 2 else "None of these is" if len(clash) > 2 else "It is not"
    return f"{what} listed with {labels(avoid).replace(' and ', ' or ')}."


def avoided(limits: Any) -> str:
    """What the user stated, for example "anything listed with peanuts, and food that is not Jain"."""
    parts = []
    if limits.allergens:
        parts.append(f"anything listed with {labels(limits.allergens).replace(' and ', ' or ')}")
    if limits.diet:
        parts.append(f"anything that is not {_DIETS[limits.diet]}")
    return " and ".join(parts)


def why(item: dict[str, Any], limits: Any, profile: Any) -> str:
    """Why a dish in the cart cannot be ordered."""
    dish, reasons = item["dish"], []
    if "contains_allergen" in item["unavailable_reasons"]:
        clash = {*limits.allergens, *profile.allergens} & {*dish["allergens"]}
        reasons.append(f"is listed with {labels(clash or dish['allergens'])}")
    if "conflicts_with_diet" in item["unavailable_reasons"]:
        diets = [diet for diet in (limits.diet, profile.diet) if diet]
        reasons.append(f"conflicts with diet: it is not {_DIETS[stricter_diet(diets[0], diets[-1])]}")
    return f"{dish['name']} {' and '.join(reasons)}"


ASKS_DIET = (
    "Which food rule should I follow: vegetarian, Jain, eggetarian (egg but no meat), or none? I'm not sure "
    "I understood it, so I won't place an order until you tell me. The menus don't say what suits a fast."
)


ASKS_RULE = (
    "Which foods are off limits, or is it a diet such as vegetarian or Jain? Until I know, I won't place an "
    "order. If there is nothing to avoid after all, say \"no restrictions\"."
)


def cannot_check(names: Iterable[str]) -> str:
    names = [*names]
    known = labels(ALLERGENS).replace(" and ", " or ")
    if UNNAMED_RULE in names:
        rest = [name for name in names if name != UNNAMED_RULE]
        return " ".join([ASKS_RULE, *([cannot_check(rest)] if rest else [])])
    unclear = UNCLEAR_DIET in names
    names = [name for name in names if name != UNCLEAR_DIET]
    if unclear and not names:
        return ASKS_DIET
    names = [name for name in names if name != UNNAMED_ALLERGY]
    if unclear:
        return f"{ASKS_DIET} {cannot_check(names or [UNNAMED_ALLERGY])}"
    if not names:
        return (
            "Which food is the allergy to? Until I know, I won't place an order. "
            f"The menus only let me check for {known}."
        )
    return (
        f"The menus have no information about {' or '.join(names)}, so I can't tell which dishes "
        "are all right, and I won't place an order with that open. Please ask the restaurant "
        "directly. To order without this request, empty the cart yourself and start again."
    )
