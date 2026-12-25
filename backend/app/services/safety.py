"""Applies an allergy or diet that the user has just stated to everything not delivered yet."""

import uuid
from dataclasses import dataclass
from typing import Any

from app.db import new_session
from app.schemas.cart import Restrictions
from app.services import cart, orders


@dataclass(frozen=True)
class SafetyCheck:
    cart: dict[str, Any]  # as view_cart returns it, with the rules saved
    removed: list[dict[str, Any]]  # cart items taken out because they break a rule
    orders: list[tuple[dict[str, Any], list[str]]]  # placed orders, and their dishes that do


def apply_rules(
    user_id: uuid.UUID,
    *,
    diet: str | None,
    allergens: tuple[str, ...],
    unverified: tuple[str, ...],
    max_total: int | None,
    remove_conflicts: bool,
    clarified: bool = False,
) -> SafetyCheck:
    """The rules last until the order is placed or the cart is emptied. Once this returns, no
    earlier confirmation can place an order."""
    stated = Restrictions(diet=diet, allergens=list(allergens), unverified=list(unverified))
    with new_session() as session:
        changed, removed = cart.restrict(
            session,
            user_id,
            stated,
            revised_max_total=max_total,
            remove_conflicts=remove_conflicts,
            clarified=clarified,
        )
        placed = orders.conflicting_orders(session, user_id, stated)
    return SafetyCheck(
        changed.model_dump(mode="json"),
        [item.model_dump(mode="json") for item in removed],
        [(order.model_dump(mode="json"), names) for order, names in placed],
    )
