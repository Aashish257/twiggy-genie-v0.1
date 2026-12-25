"""The order-status simulator.

An order's progress depends only on when it was placed, so nothing runs in the
background: due steps are recorded, with their true times, whenever the order is
read or cancelled. A restart or a second server process cannot lose or repeat one.
"""

from datetime import datetime, timedelta

_STAGES = ("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
_CANCELLABLE = frozenset({"PLACED", "ACCEPTED", "PREPARING"})


def can_cancel(status: str) -> bool:
    return status in _CANCELLABLE


def due_transitions(
    status: str,
    placed_at: datetime,
    last_change: datetime,
    now: datetime,
    stage_seconds: tuple[int, ...],
) -> list[tuple[str, datetime]]:
    """Return the steps that have become due, in order."""
    if status == "CANCELLED":
        return []
    done = _STAGES.index(status) + 1 if status in _STAGES else 0
    due = []
    for stage, seconds in list(zip(_STAGES, stage_seconds, strict=True))[done:]:
        time = placed_at + timedelta(seconds=seconds)
        if time > now:
            break
        # Never earlier than the previous step, even if the settings were shortened.
        due.append((stage, max(time, last_change)))
    return due


def next_change(
    status: str, placed_at: datetime, stage_seconds: tuple[int, ...]
) -> datetime | None:
    """When the next step is due, or None if the order has reached its end."""
    if status in ("CANCELLED", "DELIVERED"):
        return None
    done = _STAGES.index(status) + 1 if status in _STAGES else 0
    return placed_at + timedelta(seconds=stage_seconds[done])
