from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


def one_of(column: str, values: tuple[str, ...]) -> str:
    """SQL for a check that a text column holds one of the fixed values."""
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def subset_of(column: str, values: tuple[str, ...]) -> str:
    """SQL for a check that a text array holds only the fixed values."""
    return f"{column} <@ ARRAY[{', '.join(repr(value) for value in values)}]::text[]"
