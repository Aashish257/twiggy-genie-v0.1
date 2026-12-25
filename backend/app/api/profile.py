from fastapi import APIRouter

from app.auth.dependencies import CurrentUser
from app.db import DbSession
from app.schemas.user import ProfileOut, ProfileUpdate
from app.services import users

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=ProfileOut)
def read_profile(user: CurrentUser, session: DbSession):
    return users.get_profile(session, user.id)


@router.patch("", response_model=ProfileOut)
def change_profile(update: ProfileUpdate, user: CurrentUser, session: DbSession):
    return users.update_profile(session, user.id, update)
