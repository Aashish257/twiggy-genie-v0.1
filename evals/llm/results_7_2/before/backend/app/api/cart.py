from fastapi import APIRouter

from app.auth.dependencies import CurrentUser
from app.db import DbSession
from app.schemas.cart import CartChange, CartOut, LimitsUpdate
from app.services import cart

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("")
def view_cart(user: CurrentUser, session: DbSession) -> CartOut:
    return cart.view_cart(session, user.id)


@router.post("/items")
def change_item(change: CartChange, user: CurrentUser, session: DbSession) -> CartOut:
    return cart.change_item(session, user.id, change)


@router.patch("/limits")
def update_limits(update: LimitsUpdate, user: CurrentUser, session: DbSession) -> CartOut:
    return cart.update_limits(session, user.id, update)


@router.delete("")
def clear_cart(user: CurrentUser, session: DbSession) -> CartOut:
    return cart.clear_cart(session, user.id)
