import re
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    Field,
    StringConstraints,
    model_validator,
)

from app.schemas.user import Allergens, Diet, Input, reject_control_characters


def _blank_to_none(value: object) -> object:
    return None if isinstance(value, str) and not value.strip() else value


def _has_a_word(value: str) -> str:
    if not re.search(r"[^\W_]", value):
        raise ValueError("must contain a letter or digit")
    return value


Words = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=100),
    AfterValidator(reject_control_characters),
    AfterValidator(_has_a_word),
]
OptionalWords = Annotated[Words | None, BeforeValidator(_blank_to_none)]
Spice = Annotated[int, Field(ge=0, le=5)]
Sort = Literal["relevance", "rating", "price", "eta"]
UnavailableReason = Literal[
    "restaurant_closed", "outside_delivery_area", "conflicts_with_diet", "contains_allergen"
]


class DishFilters(Input):
    """Unknown filters are errors, so a misspelt limit is never silently ignored."""

    query: OptionalWords = Field(None, description="Words from a dish, restaurant or cuisine name")
    diet: Diet | None = Field(None, description="Narrows the profile's diet; cannot widen it")
    exclude_allergens: Allergens = Field([], description="Added to the profile's allergens")
    max_price: Annotated[int, Field(gt=0, le=1_000_000)] | None = Field(
        None, description="Strict limit on the price of one dish, in rupees"
    )
    min_price: Annotated[int, Field(gt=0, le=1_000_000)] | None = Field(
        None, description="Lowest price of one dish, in rupees"
    )
    max_eta: Annotated[int, Field(gt=0, le=1440)] | None = Field(
        None, description="Strict limit on delivery time, in minutes"
    )
    min_spice: Spice | None = Field(None, description="0 is mild and 5 is hottest")
    max_spice: Spice | None = Field(None, description="0 is mild and 5 is hottest")
    sort: Sort = "relevance"
    offset: Annotated[int, Field(ge=0, le=10_000)] = 0

    @model_validator(mode="after")
    def ranges_are_ordered(self) -> Self:
        if None not in (self.min_spice, self.max_spice) and self.min_spice > self.max_spice:
            raise ValueError("min_spice must not be greater than max_spice")
        if None not in (self.min_price, self.max_price) and self.min_price > self.max_price:
            raise ValueError("min_price must not be greater than max_price")
        return self


class SearchFilters(DishFilters):
    cuisine: OptionalWords = Field(None, description="Exact cuisine, such as South Indian")
    min_rating: Annotated[Decimal, Field(ge=0, le=5)] | None = Field(
        None, description="Minimum restaurant rating"
    )
    include_closed: bool = False
    limit: Annotated[int, Field(ge=1, le=50)] = 10
    dishes_per_restaurant: Annotated[int, Field(ge=1, le=25)] = 5


class MenuFilters(DishFilters):
    min_rating: Annotated[Decimal, Field(ge=0, le=5)] | None = Field(
        None, description="Minimum dish rating"
    )
    limit: Annotated[int, Field(ge=1, le=50)] = 25


# Restaurant descriptions are deliberately missing from every response: they are
# untrusted, and some contain instructions aimed at AI agents.


class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    open_hours: str
    is_open: bool
    distance_km: float | None
    can_order: bool
    unavailable_reasons: list[UnavailableReason]


class DishOut(BaseModel):
    id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int | None
    over_default_budget: bool


class DishPage(BaseModel):
    total: int
    limit: int
    offset: int
    hidden_by_diet_or_allergens: int = Field(
        description="Dishes that matched the other filters but are unsafe for this user"
    )
    hidden_because: list[str] = Field(
        [], description="What those dishes conflict with: allergens they are listed with, or the diet"
    )
    eta_from: Literal["address", "city_center"]


class SearchItem(BaseModel):
    restaurant: RestaurantOut
    matching_dishes: int
    dishes: list[DishOut]


class SearchOut(DishPage):
    items: list[SearchItem]


class MenuOut(DishPage):
    restaurant: RestaurantOut
    dishes: list[DishOut]


class DishDetailOut(BaseModel):
    dish: DishOut
    restaurant: RestaurantOut
    available: bool
    unavailable_reasons: list[UnavailableReason]
