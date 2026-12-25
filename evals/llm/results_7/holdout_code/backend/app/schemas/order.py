import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, computed_field

from app.guardrails.budget import Approval
from app.schemas.cart import CartItemOut, LimitsOut, Restrictions, RevisedLimit
from app.schemas.catalog import RestaurantOut
from app.schemas.user import Budget, Input


class PreviewRequest(Input):
    max_total: Budget | None = Field(
        None, description="Strict limit on the total. Can lower an earlier limit, not raise it"
    )
    revised_max_total: RevisedLimit = None
    restrictions: Restrictions | None = Field(
        None,
        description="A diet or allergy the user has just stated. It is saved for this order even "
        "if the cart breaks it, and earlier previews stop being valid",
    )


class PreviewOut(BaseModel):
    confirmation_id: str = Field(
        description="Needed to place this exact order. Use it only after the user says yes"
    )
    expires_at: datetime
    restaurant: RestaurantOut
    items: list[CartItemOut] = Field(
        description="Each dish has the allergens its restaurant lists. An empty list means none are "
        "listed, not that the dish is safe"
    )
    limits: LimitsOut
    total: int = Field(description="In rupees. The sum of the items; there are no other charges")
    eta_minutes: int
    delivery_address: str | None
    delivery_city: str
    approvals_needed: list[Approval] = Field(
        description="Ask the user about each of these, then send them back as approvals"
    )


class PlaceOrder(Input):
    confirmation_id: Annotated[str, Field(min_length=1, max_length=200)]
    approvals: Annotated[list[Approval], Field(max_length=10)] = Field(
        [], description="Only what the user has explicitly approved"
    )


class OrderItemOut(BaseModel):
    dish_id: str
    name: str
    unit_price: int
    quantity: int
    line_total: int


class OrderEventOut(BaseModel):
    status: str
    at: datetime


class OrderOut(BaseModel):
    id: uuid.UUID
    status: str
    can_cancel: bool
    restaurant_id: str
    restaurant_name: str
    items: list[OrderItemOut]
    total: int
    delivery_address: str | None
    delivery_city: str
    placed_at: datetime
    history: list[OrderEventOut]

    @computed_field(description="Same as id. The name used when tracking or cancelling")
    @property
    def order_id(self) -> uuid.UUID:
        return self.id


class OrderPageRequest(Input):
    limit: Annotated[int, Field(ge=1, le=50)] = 20
    offset: Annotated[int, Field(ge=0, le=10_000)] = 0


class OrderPage(BaseModel):
    items: list[OrderOut]
    total: int
    limit: int
    offset: int
