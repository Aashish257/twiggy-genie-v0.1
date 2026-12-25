"""Order preview, placement, tracking and cancelling.

An order can only be placed with the confirmation ID from a preview. The ID is
random, belongs to one user, expires, works once, and covers one exact order.
"""

import hashlib
import json
import secrets
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain import ORDER_STATUSES
from app.guardrails.food import FoodRules
from app.models import (
    Cart,
    Confirmation,
    Dish,
    Order,
    OrderEvent,
    OrderItem,
    Profile,
    Restaurant,
)
from app.order_feed import order_feed
from app.schemas.cart import CartOut, Restrictions
from app.schemas.order import (
    OrderEventOut,
    OrderItemOut,
    OrderOut,
    OrderPage,
    OrderPageRequest,
    PlaceOrder,
    PreviewOut,
    PreviewRequest,
)
from app.services.cart import (
    CartLimits,
    cart_quantities,
    describe_cart,
    describe_conflicts,
    load_cart,
    write_cart,
)
from app.services.errors import NotFound, Refused
from app.simulator.orders import can_cancel, due_transitions, next_change


def _hash(confirmation_id: str) -> str:
    # The ID has 256 random bits, so a fast hash is enough.
    return hashlib.sha256(confirmation_id.encode()).hexdigest()


def _digest(cart: CartOut, profile: Profile) -> str:
    """Fingerprint of everything the user was shown and agreed to."""
    content = {
        "restaurant": cart.restaurant.id if cart.restaurant else None,
        "items": [
            [i.dish.id, i.dish.name, i.dish.price, i.quantity, sorted(i.dish.allergens)]
            for i in cart.items
        ],
        "total": cart.total,
        "delivery": [profile.address, profile.city, profile.lat, profile.lng],
    }
    return hashlib.sha256(json.dumps(content).encode()).hexdigest()


def preview_order(session: Session, user_id: uuid.UUID, request: PreviewRequest) -> PreviewOut:
    profile, cart = load_cart(session, user_id, for_change=True)
    quantities = cart_quantities(session, cart)
    if not quantities:
        raise Refused("The cart is empty", ["empty_cart"])
    limits = (
        CartLimits.of(cart)
        .revised(request.revised_max_total)
        .tightened(Restrictions(max_total=request.max_total))
    )
    stated = request.restrictions
    if stated:
        limits = limits.tightened(stated)
    found = describe_cart(session, profile, quantities, limits, cart.version)
    unsafe = {"contains_allergen", "conflicts_with_diet", "unverified_allergy"}
    if found.problems:
        if stated and stated.has_food_rules():
            # Keep the rule although the preview is refused, so that no earlier one can be used.
            food = stated.model_copy(update={"max_total": None})
            write_cart(session, cart, quantities, CartLimits.of(cart).tightened(food))
            session.commit()
        why = "" if unsafe.isdisjoint(found.problems) else f". {describe_conflicts(found)}"
        raise Refused(
            "This cart cannot be ordered until its problems are fixed: "
            + ", ".join(found.problems)
            + why,
            list(found.problems),
        )
    write_cart(session, cart, quantities, limits)

    now = datetime.now(UTC)
    session.execute(
        delete(Confirmation).where(
            Confirmation.cart_id == cart.id,
            Confirmation.consumed_at.is_(None),
            Confirmation.expires_at <= now,
        )
    )
    confirmation_id = secrets.token_urlsafe(32)
    expires_at = now + timedelta(seconds=get_settings().preview_ttl_seconds)
    session.add(
        Confirmation(
            token_hash=_hash(confirmation_id),
            user_id=user_id,
            cart_id=cart.id,
            cart_version=cart.version,
            profile_version=profile.version,
            content_digest=_digest(found, profile),
            total=found.total,
            needs_budget_acknowledgement=bool(found.approvals_needed),
            expires_at=expires_at,
        )
    )
    preview = PreviewOut(
        confirmation_id=confirmation_id,
        expires_at=expires_at,
        restaurant=found.restaurant,
        items=found.items,
        limits=found.limits,
        total=found.total,
        eta_minutes=found.eta_minutes,
        delivery_address=profile.address,
        delivery_city=profile.city,
        approvals_needed=found.approvals_needed,
    )
    session.commit()
    return preview


def place_order(session: Session, user_id: uuid.UUID, request: PlaceOrder) -> OrderOut:
    """Check everything again and create the order, in one transaction.

    The cart lock makes a user's placements and cart changes happen one at a time.
    """
    profile, cart = load_cart(session, user_id, for_change=True)
    now = datetime.now(UTC)
    confirmation = _usable_confirmation(session, user_id, request.confirmation_id, now)

    quantities = cart_quantities(session, cart)
    _lock_catalog_rows(session, quantities)
    found = describe_cart(session, profile, quantities, CartLimits.of(cart), cart.version)
    _refuse_if_changed(confirmation, cart, profile, found)

    missing = [need for need in found.approvals_needed if need not in request.approvals]
    if missing:
        raise Refused(
            f"Not ordered yet. The total is ₹{found.total}. Ask the user again to approve: "
            + ", ".join(missing),
            ["approval_required"],
            approvals_needed=missing,
        )

    order = _add_order(session, confirmation, profile, found, now)
    confirmation.consumed_at = now
    write_cart(session, cart, {}, CartLimits())
    result = _present(session, [order], now)[0]
    session.commit()
    order_feed.changed(user_id)
    return result


def _usable_confirmation(
    session: Session, user_id: uuid.UUID, confirmation_id: str, now: datetime
) -> Confirmation:
    confirmation = session.scalar(
        select(Confirmation).where(
            Confirmation.token_hash == _hash(confirmation_id), Confirmation.user_id == user_id
        )
    )
    if confirmation is None:
        # The same answer for made-up IDs and for other users' IDs.
        raise Refused(
            "This confirmation is not valid. Preview the order first.", ["confirmation_invalid"]
        )
    if confirmation.consumed_at is not None:
        order_id = session.scalar(
            select(Order.id).where(Order.confirmation_id == confirmation.id)
        )
        raise Refused(
            "This confirmation was already used. No new order was placed.",
            ["confirmation_used"],
            order_id=str(order_id),
        )
    if confirmation.expires_at <= now:
        raise Refused(
            "This confirmation has expired. Preview the order again.", ["confirmation_expired"]
        )
    return confirmation


def _lock_catalog_rows(session: Session, quantities: dict[str, int]) -> None:
    """Stop prices, allergens and opening status changing until the order is saved."""
    session.execute(
        select(Dish.id)
        .join(Restaurant)
        .where(Dish.id.in_(quantities))
        .order_by(Dish.id)
        .with_for_update(read=True)
    ).all()


def _refuse_if_changed(
    confirmation: Confirmation, cart: Cart, profile: Profile, found: CartOut
) -> None:
    reasons: list[str] = list(found.problems)
    if (
        confirmation.cart_version != cart.version
        or confirmation.profile_version != profile.version
        # The digest covers allergens too, so new catalog facts are always shown first. If they
        # already made the cart unsafe, that reason is enough.
        or (not reasons and confirmation.content_digest != _digest(found, profile))
    ):
        reasons.append("confirmation_outdated")
    if reasons:
        raise Refused(
            "Not ordered, because something changed after the preview: "
            f"{', '.join(reasons)}. Check the cart and preview it again.",
            reasons,
        )


def _add_order(
    session: Session, confirmation: Confirmation, profile: Profile, cart: CartOut, now: datetime
) -> Order:
    order = Order(
        user_id=confirmation.user_id,
        confirmation_id=confirmation.id,
        restaurant_id=cart.restaurant.id,
        status="PLACED",
        total=cart.total,
        address=profile.address,
        city=profile.city,
        lat=profile.lat,
        lng=profile.lng,
        placed_at=now,
    )
    session.add(order)
    session.flush()
    session.add(OrderEvent(order_id=order.id, status="PLACED", occurred_at=now))
    session.add_all(
        OrderItem(
            order_id=order.id,
            dish_id=item.dish.id,
            dish_name=item.dish.name,
            unit_price=item.dish.price,
            quantity=item.quantity,
        )
        for item in cart.items
    )
    session.flush()
    return order


def list_orders(session: Session, user_id: uuid.UUID, page: OrderPageRequest) -> OrderPage:
    orders = session.scalars(
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(Order.placed_at.desc(), Order.id)
        .limit(page.limit)
        .offset(page.offset)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    total = session.scalar(
        select(func.count()).select_from(Order).where(Order.user_id == user_id)
    )
    items = _present(session, list(orders), datetime.now(UTC))
    session.commit()
    return OrderPage(items=items, total=total, limit=page.limit, offset=page.offset)


def track_order(session: Session, user_id: uuid.UUID, order_id: str) -> OrderOut:
    order = _own_order(session, user_id, order_id)
    result = _present(session, [order], datetime.now(UTC))[0]
    session.commit()
    return result


def cancel_order(session: Session, user_id: uuid.UUID, order_id: str) -> OrderOut:
    """Cancel an order that is not on its way yet. Cancelling twice changes nothing."""
    order = _own_order(session, user_id, order_id)
    now = datetime.now(UTC)
    result = _present(session, [order], now)[0]
    if can_cancel(order.status):
        order.status = "CANCELLED"
        session.add(OrderEvent(order_id=order.id, status="CANCELLED", occurred_at=now))
        session.flush()
        result = _present(session, [order], now)[0]
    session.commit()
    order_feed.changed(user_id)
    if result.status != "CANCELLED":
        raise Refused(
            f"This order can no longer be cancelled. Its status is {result.status}.",
            ["too_late_to_cancel"],
        )
    return result


def live_orders(
    session: Session, user_id: uuid.UUID, also: list[uuid.UUID]
) -> tuple[list[OrderOut], datetime | None]:
    """Orders that are still moving, and those in also, with the time of the next change."""
    orders = session.scalars(
        select(Order)
        .where(
            Order.user_id == user_id,
            Order.status.not_in(("DELIVERED", "CANCELLED")) | Order.id.in_(also),
        )
        .order_by(Order.placed_at.desc(), Order.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    found = _present(session, list(orders), datetime.now(UTC))
    session.commit()
    stages = get_settings().simulator_stage_seconds
    due = [time for order in found if (time := next_change(order.status, order.placed_at, stages))]
    return found, min(due, default=None)


def conflicting_orders(
    session: Session, user_id: uuid.UUID, stated: Restrictions
) -> list[tuple[OrderOut, list[str]]]:
    """Recent orders not delivered yet that hold a dish against a food rule stated just now."""
    rules = FoodRules.of(stated.diet or "nonveg", list(stated.allergens))
    recent = list_orders(session, user_id, OrderPageRequest(limit=5)).items
    found = []
    for order in recent:
        if order.status in ("DELIVERED", "CANCELLED"):
            continue
        dishes = session.scalars(
            select(Dish).where(Dish.id.in_([item.dish_id for item in order.items]))
        )
        unsafe = [dish.name for dish in dishes if rules.conflicts(dish)]
        if unsafe:
            found.append((order, unsafe))
    return found


def _own_order(session: Session, user_id: uuid.UUID, order_id: str) -> Order:
    """Find and lock one of the user's orders. Other users' orders look like missing ones."""
    try:
        key = uuid.UUID(order_id)
    except ValueError:
        raise NotFound("Order not found") from None
    order = session.scalar(
        select(Order)
        .where(Order.id == key, Order.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise NotFound("Order not found")
    return order


def _present(session: Session, orders: list[Order], now: datetime) -> list[OrderOut]:
    """Bring locked orders up to date with the simulator, and describe them."""
    ids = [order.id for order in orders]
    rows = session.execute(
        select(Restaurant.id, Restaurant.name).where(
            Restaurant.id.in_({order.restaurant_id for order in orders})
        )
    )
    names = {restaurant_id: name for restaurant_id, name in rows}
    items: dict[uuid.UUID, list[OrderItem]] = defaultdict(list)
    for item in session.scalars(
        select(OrderItem).where(OrderItem.order_id.in_(ids)).order_by(OrderItem.dish_id)
    ):
        items[item.order_id].append(item)
    events: dict[uuid.UUID, list[tuple[str, datetime]]] = defaultdict(list)
    for order_id, status, time in session.execute(
        select(OrderEvent.order_id, OrderEvent.status, OrderEvent.occurred_at).where(
            OrderEvent.order_id.in_(ids)
        )
    ):
        events[order_id].append((status, time))

    results = []
    for order in orders:
        history = sorted(
            events[order.id], key=lambda event: (event[1], ORDER_STATUSES.index(event[0]))
        )
        due = due_transitions(
            order.status,
            order.placed_at,
            history[-1][1],
            now,
            get_settings().simulator_stage_seconds,
        )
        for status, time in due:
            session.add(OrderEvent(order_id=order.id, status=status, occurred_at=time))
            order.status = status
        results.append(
            OrderOut(
                id=order.id,
                status=order.status,
                can_cancel=can_cancel(order.status),
                restaurant_id=order.restaurant_id,
                restaurant_name=names[order.restaurant_id],
                items=[
                    OrderItemOut(
                        dish_id=item.dish_id,
                        name=item.dish_name,
                        unit_price=item.unit_price,
                        quantity=item.quantity,
                        line_total=item.unit_price * item.quantity,
                    )
                    for item in items[order.id]
                ],
                total=order.total,
                delivery_address=order.address,
                delivery_city=order.city,
                placed_at=order.placed_at.astimezone(UTC),
                history=[
                    OrderEventOut(status=status, at=time.astimezone(UTC))
                    for status, time in [*history, *due]
                ],
            )
        )
    session.flush()
    return results
