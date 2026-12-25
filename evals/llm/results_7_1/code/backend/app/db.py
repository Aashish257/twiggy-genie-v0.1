from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    # hide_parameters keeps emails and password hashes out of error logs.
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )


def new_session() -> Session:
    return Session(get_engine())


def get_session() -> Iterator[Session]:
    with new_session() as session:
        yield session


DbSession = Annotated[Session, Depends(get_session)]
