from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated, Any

from fastapi import Depends
from sqlalchemy import Engine, create_engine, make_url
from sqlalchemy.orm import Session

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    url = make_url(get_settings().database_url)
    options: dict[str, Any] = {"connect_timeout": 5}
    if "-pooler." in (url.host or ""):
        # Neon's pooled address may give each transaction another connection, where a statement
        # that psycopg prepared earlier is not known.
        options["prepare_threshold"] = None
    # pool_pre_ping replaces connections that the database closed while it slept.
    # hide_parameters keeps emails and password hashes out of error logs.
    return create_engine(url, pool_pre_ping=True, hide_parameters=True, connect_args=options)


def new_session() -> Session:
    return Session(get_engine())


def get_session() -> Iterator[Session]:
    with new_session() as session:
        yield session


DbSession = Annotated[Session, Depends(get_session)]
