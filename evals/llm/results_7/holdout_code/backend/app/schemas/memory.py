from datetime import datetime

from pydantic import BaseModel


class RememberedItem(BaseModel):
    dish_id: str
    name: str
    quantity: int


class RememberedOrder(BaseModel):
    """The same dishes from the same restaurant, however often the user has ordered them."""

    restaurant_id: str
    restaurant_name: str
    items: list[RememberedItem]
    times: int
    last_ordered_at: datetime


class MemoryOut(BaseModel):
    enabled: bool
    # Most ordered first. Always empty while the memory is off.
    orders: list[RememberedOrder]
