from fastapi import APIRouter, status

from app.auth.dependencies import CurrentUser
from app.db import DbSession
from app.schemas.memory import MemoryOut
from app.services import memory

router = APIRouter(prefix="/api/memory", tags=["order memory"])


@router.get("")
def read_memory(user: CurrentUser, session: DbSession) -> MemoryOut:
    """What Genie remembers. Switched on and off with remember_orders in the profile."""
    return memory.read(session, user.id)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def forget_orders(user: CurrentUser, session: DbSession) -> None:
    memory.forget(session, user.id)
