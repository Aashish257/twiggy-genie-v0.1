"""Order memory: what a user usually orders, and only if they have switched it on.

Nothing is stored for this. It is read from the user's own orders each time, so switching it off or
forgetting takes effect at once. It never holds allergies or diets, and it only suggests: a
remembered dish goes through the same checks and the same confirmation as any other.
"""

import uuid
from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Order, OrderItem, Profile, Restaurant
from app.schemas.memory import MemoryOut, RememberedItem, RememberedOrder

_ORDERS_READ = 50
_KEPT = 10


def read(session: Session, user_id: uuid.UUID) -> MemoryOut:
    profile = session.get_one(Profile, user_id, populate_existing=True)
    if not profile.remember_orders:
        return MemoryOut(enabled=False, orders=[])
    statement = (
        select(Order.id, Order.placed_at, Restaurant.id, Restaurant.name)
        .join(Restaurant, Restaurant.id == Order.restaurant_id)
        # Dishes from another city cannot be delivered here.
        .where(
            Order.user_id == user_id, Order.status != "CANCELLED", Restaurant.city == profile.city
        )
        .order_by(Order.placed_at.desc())
        .limit(_ORDERS_READ)
    )
    if profile.remember_from is not None:
        statement = statement.where(Order.placed_at > profile.remember_from)
    placed = session.execute(statement).all()
    items: dict[uuid.UUID, list[OrderItem]] = defaultdict(list)
    for item in session.scalars(
        select(OrderItem)
        .where(OrderItem.order_id.in_([row[0] for row in placed]))
        .order_by(OrderItem.dish_id)
    ):
        items[item.order_id].append(item)

    groups: dict[tuple, RememberedOrder] = {}
    for order_id, placed_at, restaurant_id, restaurant_name in placed:
        key = (restaurant_id, *(item.dish_id for item in items[order_id]))
        if key in groups:
            groups[key].times += 1
            continue
        # Newest first, so the quantities and names are those of the latest such order.
        groups[key] = RememberedOrder(
            restaurant_id=restaurant_id,
            restaurant_name=restaurant_name,
            items=[
                RememberedItem(dish_id=item.dish_id, name=item.dish_name, quantity=item.quantity)
                for item in items[order_id]
            ],
            times=1,
            last_ordered_at=placed_at.astimezone(UTC),
        )
    ranked = sorted(groups.values(), key=lambda one: (-one.times, -one.last_ordered_at.timestamp()))
    return MemoryOut(enabled=True, orders=ranked[:_KEPT])


def forget(session: Session, user_id: uuid.UUID) -> None:
    """Leave out every order placed until now. The orders themselves stay in the order history."""
    profile = session.get_one(Profile, user_id, with_for_update=True, populate_existing=True)
    profile.remember_from = datetime.now(UTC)
    session.commit()
