from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.guardrails.budget import Approval
from app.schemas.catalog import DishOut, RestaurantOut, UnavailableReason
from app.schemas.user import Allergens, Budget, Diet, Input, Unverified

MAX_QUANTITY = 50


RevisedLimit = Annotated[
    Budget | None,
    Field(
        description="Replaces an earlier max_total, even with a higher one. Send this only when "
        "the user has just changed their own limit"
    ),
]


class Restrictions(Input):
    """Limits stated for this request. They add to the profile and to earlier limits."""

    diet: Diet | None = None
    allergens: Allergens = []
    max_total: Budget | None = Field(None, description="Strict limit on the cart total, in rupees")
    unverified: Unverified = Field(
        [],
        description="Allergies the user stated that are not in the allergens list, such as sesame. "
        "The catalog cannot check them, so the cart cannot be ordered while they stand",
    )

    def has_food_rules(self) -> bool:
        return bool(self.diet or self.allergens or self.unverified)


class CartChange(Input):
    dish_id: str = Field(description="For example D0001, from a search or menu")
    operation: Literal["add", "set", "remove"] = Field(
        "add", description="set replaces the quantity; remove takes the whole dish out"
    )
    quantity: Annotated[int, Field(ge=1, le=MAX_QUANTITY, strict=True)] | None = Field(
        None,
        description="How many to add (default 1), or the new quantity for set. Not used by remove",
    )
    restrictions: Restrictions | None = Field(
        None, description="What the user asked for in this request. Can only tighten earlier ones"
    )
    revised_max_total: RevisedLimit = None
    start_new_cart: bool = Field(
        False,
        description="First drop every dish and restriction in the cart. Ask the user before "
        "using this if the cart has dishes in it",
    )

    @model_validator(mode="after")
    def operation_has_what_it_needs(self) -> Self:
        if self.operation == "remove":
            if self.quantity is not None:
                raise ValueError("remove takes the whole dish out; use set to lower the quantity")
            if self.restrictions or self.revised_max_total or self.start_new_cart:
                raise ValueError("remove cannot be combined with limits or start_new_cart")
        elif self.quantity is None:
            if self.operation == "set":
                raise ValueError("set needs a quantity")
            self.quantity = 1
        return self


class LimitsUpdate(Input):
    """Replaces the limits that are sent. Use only when the user revises them.

    Null removes the diet or total limit. The profile's own rules always remain.
    """

    diet: Diet | None = None
    allergens: Allergens = []
    max_total: Budget | None = None

    def changes(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)


class LimitsOut(BaseModel):
    diet: str | None
    allergens: list[str]
    max_total: int | None
    unverified: list[str] = Field(
        [],
        description="Stated allergies that the catalog cannot check. Left out if there are none",
        exclude_if=lambda names: not names,
    )


Problem = UnavailableReason | Literal["over_request_limit", "unverified_allergy"]


class CartItemOut(BaseModel):
    dish: DishOut
    quantity: int
    line_total: int
    unavailable_reasons: list[UnavailableReason]


class CartOut(BaseModel):
    version: int = Field(description="0 until the first change")
    restaurant: RestaurantOut | None
    items: list[CartItemOut]
    item_count: int
    total: int
    eta_minutes: int | None
    limits: LimitsOut
    problems: list[Problem] = Field(description="Must be fixed before the cart can be ordered")
    approvals_needed: list[Approval] = Field(description="The user must explicitly approve these")
    ready_for_preview: bool
