"""The user's single cart.

Each change works out the resulting cart, checks it, and only then writes it. The
cart row is locked throughout, so simultaneous changes are applied one at a time.
"""

import uuid
from dataclasses import dataclass, replace
from typing import Self

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.domain import UNCLEAR_DIET, UNNAMED_ALLERGY, UNNAMED_RULE
from app.guardrails.budget import approvals_needed
from app.guardrails.food import FoodRules, stricter_diet
from app.models import Cart, CartItem, Dish, Profile, Restaurant
from app.schemas.cart import (
    MAX_QUANTITY,
    CartChange,
    CartItemOut,
    CartOut,
    LimitsOut,
    LimitsUpdate,
    Restrictions,
)
from app.services.catalog import dish_eta, dish_out, find_record, restaurant_out
from app.services.delivery import delivery_point
from app.services.errors import NotFound, Refused


@dataclass(frozen=True)
class CartLimits:
    diet: str | None = None
    allergens: tuple[str, ...] = ()
    max_total: int | None = None
    unverified: tuple[str, ...] = ()

    @classmethod
    def of(cls, cart: Cart) -> Self:
        return cls(
            cart.request_diet,
            tuple(cart.request_allergens),
            cart.request_max_total,
            tuple(cart.request_unverified),
        )

    def revised(self, max_total: int | None) -> Self:
        """Replace the total limit, if the user gave a new one."""
        return self if max_total is None else replace(self, max_total=max_total)

    def tightened(self, extra: Restrictions) -> Self:
        totals = [total for total in (self.max_total, extra.max_total) if total is not None]
        diets = [diet for diet in (self.diet, extra.diet) if diet is not None]
        return replace(
            self,
            diet=stricter_diet(diets[0], diets[-1]) if diets else None,
            allergens=tuple(sorted({*self.allergens, *extra.allergens})),
            max_total=min(totals, default=None),
            unverified=tuple(sorted({*self.unverified, *extra.unverified})),
        )


type Quantities = dict[str, int]


def load_cart(
    session: Session, user_id: uuid.UUID, *, for_change: bool
) -> tuple[Profile, Cart | None]:
    """Lock and read the profile and cart, always in that order.

    The shared profile lock stops the diet or allergens changing halfway through.
    """
    profile = session.get_one(
        Profile, user_id, with_for_update={"read": True}, populate_existing=True
    )
    if for_change:
        session.execute(
            insert(Cart).values(user_id=user_id).on_conflict_do_nothing(index_elements=["user_id"])
        )
    cart = session.scalar(
        select(Cart)
        .where(Cart.user_id == user_id)
        .with_for_update(read=not for_change)
        .execution_options(populate_existing=True)
    )
    return profile, cart


def cart_quantities(session: Session, cart: Cart) -> Quantities:
    rows = session.execute(
        select(CartItem.dish_id, CartItem.quantity).where(CartItem.cart_id == cart.id)
    )
    return {dish_id: quantity for dish_id, quantity in rows}


def describe_cart(
    session: Session, profile: Profile, quantities: Quantities, limits: CartLimits, version: int
) -> CartOut:
    """Price and check a cart against the current catalog, profile and limits."""
    rows = session.execute(
        select(Dish, Restaurant)
        .join(Restaurant)
        .where(Dish.id.in_(quantities))
        .order_by(Dish.id)
        .execution_options(populate_existing=True)
    ).all()
    point = delivery_point(session, profile)
    rules = FoodRules.of(profile.diet, profile.allergens).tightened(
        limits.diet, list(limits.allergens)
    )

    restaurant = None
    items = []
    for dish, place in rows:
        delivery = point.delivery_from(place)
        restaurant = restaurant or restaurant_out(place, delivery)
        items.append(
            CartItemOut(
                dish=dish_out(dish, dish_eta(dish, delivery), profile),
                quantity=quantities[dish.id],
                line_total=dish.price * quantities[dish.id],
                unavailable_reasons=[*delivery.unavailable_reasons, *rules.conflicts(dish)],
            )
        )

    total = sum(item.line_total for item in items)
    problems = list(dict.fromkeys(reason for item in items for reason in item.unavailable_reasons))
    if limits.max_total is not None and total > limits.max_total:
        problems.append("over_request_limit")
    if limits.unverified and items:
        problems.append("unverified_allergy")
    etas = [item.dish.eta_minutes for item in items]
    return CartOut(
        version=version,
        restaurant=restaurant,
        items=items,
        item_count=sum(quantities.values()),
        total=total,
        eta_minutes=None if None in etas else max(etas, default=None),
        limits=LimitsOut(
            diet=limits.diet,
            allergens=list(limits.allergens),
            max_total=limits.max_total,
            unverified=list(limits.unverified),
        ),
        problems=problems,
        approvals_needed=approvals_needed(total, profile.default_budget),
        ready_for_preview=bool(items) and not problems,
    )


def _refuse_if_broken(before: CartOut, after: CartOut) -> None:
    """Refuse a cart that would hold an unsafe or unavailable dish, or go further over the
    user's limit."""
    unavailable = [item for item in after.items if item.unavailable_reasons]
    if unavailable:
        names = "; ".join(
            f"{item.dish.name} ({', '.join(item.unavailable_reasons)})" for item in unavailable
        )
        raise Refused(
            f"Not changed, because these dishes cannot be ordered: {names}",
            [
                reason
                for reason in after.problems
                if reason not in ("over_request_limit", "unverified_allergy")
            ],
        )
    limit = after.limits.max_total
    if limit is not None and after.total > limit and after.total > before.total:
        raise Refused(
            f"Not changed, because the total would be ₹{after.total}, over the ₹{limit} limit "
            "set for this request. Only the user can revise that limit.",
            ["over_request_limit"],
        )


def view_cart(session: Session, user_id: uuid.UUID) -> CartOut:
    profile, cart = load_cart(session, user_id, for_change=False)
    if cart is None:
        return describe_cart(session, profile, {}, CartLimits(), version=0)
    return describe_cart(session, profile, cart_quantities(session, cart), CartLimits.of(cart), cart.version)


def change_item(session: Session, user_id: uuid.UUID, change: CartChange) -> CartOut:
    profile, cart = load_cart(session, user_id, for_change=True)
    old_quantities, old_limits = cart_quantities(session, cart), CartLimits.of(cart)
    if change.start_new_cart:
        old_quantities, old_limits = {}, CartLimits()
    current = old_quantities.get(change.dish_id, 0)

    if change.operation == "remove":
        if not current:
            raise NotFound("That dish is not in the cart")
        quantities = {key: count for key, count in old_quantities.items() if key != change.dish_id}
        return _save(session, profile, cart, quantities, old_limits)

    dish = find_record(session, Dish, r"D[0-9]{4}", change.dish_id)
    quantity = change.quantity + (current if change.operation == "add" else 0)
    if quantity > MAX_QUANTITY:
        raise Refused(
            f"Not changed, because a cart can hold at most {MAX_QUANTITY} of one dish",
            ["quantity_limit"],
        )
    before = describe_cart(session, profile, old_quantities, old_limits, cart.version)
    if before.restaurant is not None and before.restaurant.id != dish.restaurant_id:
        raise Refused(
            f"Not changed, because the cart already has dishes from {before.restaurant.name}. "
            "Ask the user before clearing it to order from another restaurant.",
            ["different_restaurant"],
        )

    quantities = old_quantities | {dish.id: quantity}
    limits = old_limits.revised(change.revised_max_total)
    if change.restrictions:
        limits = limits.tightened(change.restrictions)
        _keep_if_cart_conflicts(session, profile, cart, change.restrictions)
    # Lowering a quantity is always allowed, so that a broken cart can be repaired.
    if quantity > current or limits != old_limits:
        _refuse_if_broken(
            before, describe_cart(session, profile, quantities, limits, cart.version)
        )
    return _save(session, profile, cart, quantities, limits)


def _keep_if_cart_conflicts(
    session: Session, profile: Profile, cart: Cart, stated: Restrictions
) -> None:
    """If a dish already in the cart breaks a food rule the user has just stated, save the rule
    before refusing the change. Otherwise an earlier confirmation could still order that dish."""
    quantities = cart_quantities(session, cart)
    limits = CartLimits.of(cart).tightened(stated.model_copy(update={"max_total": None}))
    if limits == CartLimits.of(cart):
        return
    found = describe_cart(session, profile, quantities, limits, cart.version)
    unsafe = {"contains_allergen", "conflicts_with_diet", "unverified_allergy"}
    if unsafe.isdisjoint(found.problems):
        return
    saved = _save(session, profile, cart, quantities, limits)
    raise Refused(
        "The new restriction is saved, and earlier previews are no longer valid. "
        + describe_conflicts(saved),
        list(saved.problems),
    )


def describe_conflicts(cart: CartOut) -> str:
    """Which dishes break which rule, from the catalog's own data."""
    parts = []
    for item in cart.items:
        if "contains_allergen" in item.unavailable_reasons:
            listed = ", ".join(item.dish.allergens)
            parts.append(f"{item.dish.name} ({item.dish.id}) is listed with: {listed}.")
        if "conflicts_with_diet" in item.unavailable_reasons:
            parts.append(f"{item.dish.name} ({item.dish.id}) does not fit the diet.")
    if "unverified_allergy" in cart.problems:
        names = ", ".join(cart.limits.unverified)
        parts.append(f"The catalog has no data about: {names}. Nothing can be ordered until the cart is emptied.")
    return " ".join(parts) + " Remove what conflicts, then preview again."


def restrict(
    session: Session,
    user_id: uuid.UUID,
    stated: Restrictions,
    *,
    revised_max_total: int | None = None,
    remove_conflicts: bool,
    clarified: bool = False,
) -> tuple[CartOut, list[CartItemOut]]:
    """Apply food rules that the user has just stated to the current order only.

    Always saved, even if the cart now breaks them. The new cart version makes every earlier
    confirmation useless, also when the rules are the same as before. The profile is not touched.
    Returns the cart and what was removed. clarified: the user has just answered which diet or
    restriction they meant, so that question is closed. Nothing else ever closes it, except a new cart.
    """
    profile, cart = load_cart(session, user_id, for_change=True)
    cart.version += 1
    quantities = cart_quantities(session, cart)
    limits = CartLimits.of(cart).revised(revised_max_total).tightened(stated)
    if stated.allergens or set(stated.unverified) - {UNNAMED_ALLERGY, UNCLEAR_DIET, UNNAMED_RULE}:
        # Now it has a name.
        named = tuple(name for name in limits.unverified if name != UNNAMED_ALLERGY)
        limits = replace(limits, unverified=named)
    if clarified:
        closed = {UNCLEAR_DIET, UNNAMED_RULE} - {*stated.unverified}
        limits = replace(limits, unverified=tuple(name for name in limits.unverified if name not in closed))
    found = describe_cart(session, profile, quantities, limits, cart.version)
    food = {"contains_allergen", "conflicts_with_diet"}
    unsafe = [item for item in found.items if food.intersection(item.unavailable_reasons)]
    removed = unsafe if remove_conflicts else []
    gone = {item.dish.id for item in removed}
    kept = {dish_id: count for dish_id, count in quantities.items() if dish_id not in gone}
    return _save(session, profile, cart, kept, limits), removed


def update_limits(session: Session, user_id: uuid.UUID, update: LimitsUpdate) -> CartOut:
    """Revise the request's limits. A cart that no longer fits is kept, but flagged."""
    profile, cart = load_cart(session, user_id, for_change=True)
    changes = update.changes()
    for name in ("allergens", "unverified"):
        if name in changes:
            changes[name] = tuple(changes[name])
    limits = replace(CartLimits.of(cart), **changes)
    return _save(session, profile, cart, cart_quantities(session, cart), limits)


def clear_cart(session: Session, user_id: uuid.UUID) -> CartOut:
    """Start again: remove every dish and every limit set for the request."""
    profile, cart = load_cart(session, user_id, for_change=True)
    return _save(session, profile, cart, {}, CartLimits())


def _save(
    session: Session, profile: Profile, cart: Cart, quantities: Quantities, limits: CartLimits
) -> CartOut:
    write_cart(session, cart, quantities, limits)
    result = describe_cart(session, profile, quantities, limits, cart.version)
    session.commit()
    return result


def write_cart(
    session: Session, cart: Cart, quantities: Quantities, limits: CartLimits
) -> None:
    """Write what changed, and raise the version if anything did. The caller commits."""
    old_quantities = cart_quantities(session, cart)
    removed = old_quantities.keys() - quantities.keys()
    written = {key: count for key, count in quantities.items() if old_quantities.get(key) != count}
    if removed:
        session.execute(
            delete(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id.in_(removed))
        )
    if written:
        statement = insert(CartItem).values(
            [
                {"cart_id": cart.id, "dish_id": dish_id, "quantity": quantity}
                for dish_id, quantity in written.items()
            ]
        )
        session.execute(
            statement.on_conflict_do_update(
                index_elements=["cart_id", "dish_id"],
                set_={"quantity": statement.excluded.quantity},
            )
        )
    if removed or written or limits != CartLimits.of(cart):
        cart.request_diet = limits.diet
        cart.request_allergens = list(limits.allergens)
        cart.request_max_total = limits.max_total
        cart.request_unverified = list(limits.unverified)
        cart.version += 1
        session.flush()
