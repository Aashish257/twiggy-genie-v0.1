"""Copy the validated catalog into the database. Safe to run repeatedly."""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import literal_column, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.dataset import Dataset, Record
from app.models import Dish, Restaurant


class SeedError(RuntimeError):
    pass


@dataclass(frozen=True)
class SeedResult:
    inserted: int
    updated: int
    unchanged: int


def _row(record: Record) -> dict:
    return record.model_dump() | {"rating": Decimal(str(record.rating))}


def _upsert(session: Session, model: type[Restaurant] | type[Dish], rows: list[dict]) -> list[bool]:
    """Return one entry per written row: True if inserted, False if updated."""
    statement = insert(model).values(rows)
    columns = [column.name for column in model.__table__.columns if column.name != "id"]
    statement = statement.on_conflict_do_update(
        index_elements=["id"],
        set_={name: statement.excluded[name] for name in columns},
        # Leave rows that already match untouched.
        where=or_(
            *(model.__table__.c[name].is_distinct_from(statement.excluded[name]) for name in columns)
        ),
    ).returning(literal_column("(xmax = 0)"))  # xmax is 0 only for a newly inserted row
    return list(session.scalars(statement))


def _verify(session: Session, model: type[Restaurant] | type[Dish], rows: list[dict]) -> None:
    """Compare every stored row with the dataset."""
    columns = model.__table__.columns
    stored = {row["id"]: dict(row) for row in session.execute(select(*columns)).mappings()}
    expected = {row["id"]: row for row in rows}
    wrong = sorted(
        key for key in stored.keys() | expected.keys() if stored.get(key) != expected.get(key)
    )
    if wrong:
        raise SeedError(
            f"{model.__tablename__}: {len(wrong)} row(s) differ from the dataset: "
            + ", ".join(wrong[:20])
        )


def seed(session: Session, dataset: Dataset) -> SeedResult:
    """Write and verify the catalog. The caller commits, so a failure changes nothing."""
    batches = [
        (Restaurant, [_row(record) for record in dataset.restaurants]),
        (Dish, [_row(record) for record in dataset.dishes]),
    ]
    written: list[bool] = []
    for model, rows in batches:
        written += _upsert(session, model, rows)
        _verify(session, model, rows)
    inserted = sum(written)
    total = sum(len(rows) for _, rows in batches)
    return SeedResult(inserted, len(written) - inserted, total - len(written))
