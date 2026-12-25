"""Daily limits that survive a restart. The day is Google's, which ends at midnight Pacific time."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from app.db import new_session
from app.models import DailyUsage

_PACIFIC = ZoneInfo("America/Los_Angeles")
_KEPT = timedelta(days=7)


def today() -> date:
    return datetime.now(_PACIFIC).date()


def next_day_in_india() -> str:
    """The Indian time of day at which a new day of quota starts."""
    midnight = datetime.combine(today() + timedelta(days=1), time(), _PACIFIC)
    return midnight.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%H:%M")


def take(subject: str, limit: int) -> bool:
    """Count one use, or return False if the limit of the day is reached. One statement does both, so
    simultaneous requests cannot pass the limit together."""
    if limit < 1:
        return False
    day = today()
    statement = (
        insert(DailyUsage)
        .values(day=day, subject=subject, used=1)
        .on_conflict_do_update(
            index_elements=["day", "subject"],
            set_={"used": DailyUsage.used + 1},
            where=DailyUsage.used < limit,
        )
        .returning(DailyUsage.used)
    )
    with new_session() as session:
        used = session.scalar(statement)
        if used == 1:
            session.execute(delete(DailyUsage).where(DailyUsage.day < day - _KEPT))
        session.commit()
    return used is not None
