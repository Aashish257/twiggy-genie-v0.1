from typing import Annotated

from fastapi import APIRouter, Query

from app.auth.dependencies import CurrentUser
from app.db import DbSession
from app.schemas.catalog import DishDetailOut, MenuFilters, MenuOut, SearchFilters, SearchOut
from app.services import catalog, users

router = APIRouter(prefix="/api", tags=["catalog"])


@router.get("/restaurants")
def search_restaurants(
    filters: Annotated[SearchFilters, Query()], user: CurrentUser, session: DbSession
) -> SearchOut:
    return catalog.search_restaurants(session, users.get_profile(session, user.id), filters)


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str,
    filters: Annotated[MenuFilters, Query()],
    user: CurrentUser,
    session: DbSession,
) -> MenuOut:
    profile = users.get_profile(session, user.id)
    return catalog.get_menu(session, profile, restaurant_id, filters)


@router.get("/dishes/{dish_id}")
def get_dish(dish_id: str, user: CurrentUser, session: DbSession) -> DishDetailOut:
    return catalog.get_dish(session, users.get_profile(session, user.id), dish_id)
