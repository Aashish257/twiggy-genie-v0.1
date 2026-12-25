"""Diet and allergen rules. Every part of the app that offers, adds or orders a dish
must use these, so that the rules cannot differ between them."""

from dataclasses import dataclass
from typing import Self

from app.models import Dish

_VEG_TYPES_BY_DIET = {
    "veg": frozenset({"veg"}),
    "jain": frozenset({"veg"}),  # and the dish must be marked jain_friendly
    "eggetarian": frozenset({"veg", "egg"}),
    "nonveg": frozenset({"veg", "egg", "nonveg"}),
}

# Each diet allows only dishes that every later one also allows.
_STRICTEST_FIRST = ("jain", "veg", "eggetarian", "nonveg")


def stricter_diet(first: str, second: str) -> str:
    return min(first, second, key=_STRICTEST_FIRST.index)


@dataclass(frozen=True)
class FoodRules:
    veg_types: frozenset[str]
    jain_only: bool
    allergens: frozenset[str]

    @classmethod
    def of(cls, diet: str, allergens: list[str]) -> Self:
        return cls(_VEG_TYPES_BY_DIET[diet], diet == "jain", frozenset(allergens))

    def tightened(self, diet: str | None, allergens: list[str]) -> Self:
        """Add a request's restrictions. The result is never looser than either."""
        extra = type(self).of(diet or "nonveg", allergens)
        return type(self)(
            self.veg_types & extra.veg_types,
            self.jain_only or extra.jain_only,
            self.allergens | extra.allergens,
        )

    @property
    def diet(self) -> str:
        """The name of the diet that these rules amount to."""
        if self.jain_only:
            return "jain"
        return next(name for name in _STRICTEST_FIRST if _VEG_TYPES_BY_DIET[name] == self.veg_types and name != "jain")

    def conflicts(self, dish: Dish) -> list[str]:
        reasons = []
        if dish.veg_type not in self.veg_types or (self.jain_only and not dish.jain_friendly):
            reasons.append("conflicts_with_diet")
        if self.allergens.intersection(dish.allergens):
            reasons.append("contains_allergen")
        return reasons

    def allows(self, dish: Dish) -> bool:
        return not self.conflicts(dish)
