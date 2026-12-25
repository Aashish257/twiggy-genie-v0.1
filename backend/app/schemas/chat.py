from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.cart import CartItemOut, LimitsOut
from app.schemas.catalog import DishOut, RestaurantOut
from app.schemas.user import Input

RequestId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{8,64}$")]


class ChatMessage(Input):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    request_id: RequestId | None = Field(
        None, description="Made by the client. Sending the same one again never repeats the work"
    )
    confirms: Annotated[str, StringConstraints(max_length=64)] | None = Field(
        None, description="The ref of the preview that a confirm button belongs to"
    )
    review_order: bool = Field(False, description="Show the cart as an order, without the model")


class ToolCallOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tool: str
    arguments: dict[str, Any]
    ok: bool
    reasons: list[str]
    by: Literal["model", "app"]
    milliseconds: int


class ModelUseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    calls: int
    prompt_tokens: int
    largest_prompt: int
    output_tokens: int
    seconds: float
    output_seconds: float
    provider: str | None
    model: str | None


class ShownPreview(BaseModel):
    """An order preview from the backend. The confirmation ID is left out on purpose."""

    ref: str
    expires_at: str
    restaurant: RestaurantOut
    items: list[CartItemOut]
    limits: LimitsOut
    total: int
    eta_minutes: int
    delivery_address: str | None
    delivery_city: str
    approvals_needed: list[str]


class FoundDish(BaseModel):
    dish: DishOut
    restaurant: RestaurantOut


class ChatLimits(BaseModel):
    """What the user has asked for in this chat, on top of the profile."""

    diet: str | None
    allergens: list[str]
    max_total: int | None
    max_price: int | None
    max_eta: int | None
    unverified: list[str] = Field([], description="Stated allergies the menus cannot answer")


class ChatReply(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    text: str
    note: str = Field(description="The text without what preview and order already say")
    preview: ShownPreview | None
    uncertain: bool = Field(description="An order was sent, but it may or may not be placed")
    dishes: list[FoundDish]
    dishes_are_alternatives: bool
    limits: ChatLimits
    awaiting: Literal["confirmation", "budget_approval"] | None = Field(
        description="What a plain yes would agree to"
    )
    order: dict[str, Any] | None
    error: str | None
    tool_calls: list[ToolCallOut]
    model_use: ModelUseOut
    seconds: float


class ExchangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    request_id: str
    message: str
    reply: ChatReply


class ChatState(BaseModel):
    running: str | None = Field(description="The request that is still being answered")
    exchanges: list[ExchangeOut]
    cloud: list[str] = Field([], description="The companies that receive the messages, if any")
