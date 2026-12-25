import itertools

import pytest
from pydantic import ValidationError

from app.domain import DIETS
from app.guardrails.budget import approvals_needed
from app.guardrails.food import FoodRules, stricter_diet
from app.models import Dish
from app.schemas.cart import CartChange, LimitsUpdate


@pytest.mark.parametrize(
    ("total", "default_budget", "expected"),
    [
        (0, None, []),
        (500, 500, []),
        (501, 500, ["over_default_budget"]),
        (2000, None, []),
        (2001, None, ["over_2000"]),
        (2000, 5000, []),
        (2001, 5000, ["over_2000"]),
        (2001, 500, ["over_default_budget", "over_2000"]),
    ],
)
def test_approval_boundaries(total, default_budget, expected):
    assert approvals_needed(total, default_budget) == expected


def test_the_stricter_diet_allows_only_what_both_diets_allow():
    dishes = [
        Dish(veg_type=veg_type, jain_friendly=jain, allergens=[])
        for veg_type, jain in [("veg", False), ("veg", True), ("egg", False), ("nonveg", False)]
    ]
    for first, second in itertools.product(DIETS, DIETS):
        combined = FoodRules.of(stricter_diet(first, second), [])
        both = FoodRules.of(first, []), FoodRules.of(second, [])
        for dish in dishes:
            assert combined.allows(dish) == all(rules.allows(dish) for rules in both)


def test_quantity_defaults():
    assert CartChange(dish_id="D0001").quantity == 1
    assert CartChange(dish_id="D0001", operation="remove").quantity is None


@pytest.mark.parametrize(
    "change",
    [
        {"quantity": 0}, {"quantity": -1}, {"quantity": 51}, {"quantity": 1.5}, {"quantity": 2.0},
        {"quantity": "2"}, {"quantity": True}, {"quantity": 10**30},
        {"operation": "set"},  # must say how many
        {"operation": "remove", "quantity": 1},  # ambiguous: one of them, or the dish?
        {"operation": "clear"}, {"dish_id": None}, {"price": 1}, {"total": 1}, {"user_id": "x"},
        {"cart_id": "x"}, {"restrictions": {"max_total": 0}}, {"restrictions": {"diet": "vegan"}},
        {"restrictions": {"allergens": ["sesame"]}}, {"restrictions": {"max_price": 100}},
        {"operation": "remove", "restrictions": {"max_total": 100}},
    ],
    ids=str,
)
def test_invalid_changes_are_rejected(change):
    with pytest.raises(ValidationError):
        CartChange(**({"dish_id": "D0001"} | change))


def test_limits_can_be_cleared_only_where_that_makes_sense():
    assert LimitsUpdate(max_total=None, diet=None).changes() == {"max_total": None, "diet": None}
    assert LimitsUpdate(allergens=[]).changes() == {"allergens": []}
    with pytest.raises(ValidationError):
        LimitsUpdate(allergens=None)
