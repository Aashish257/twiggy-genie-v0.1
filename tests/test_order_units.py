from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.schemas.order import PlaceOrder, PreviewRequest
from app.simulator.orders import can_cancel, due_transitions

START = datetime(2026, 1, 1, tzinfo=UTC)
STAGES = (30, 60, 180, 300)


def after(seconds):
    return START + timedelta(seconds=seconds)


@pytest.mark.parametrize(
    ("status", "elapsed", "expected"),
    [
        ("PLACED", 0, []),
        ("PLACED", 29.999, []),
        ("PLACED", 30, [("ACCEPTED", 30)]),
        ("ACCEPTED", 59, []),
        ("ACCEPTED", 60, [("PREPARING", 60)]),
        ("PREPARING", 180, [("OUT_FOR_DELIVERY", 180)]),
        ("OUT_FOR_DELIVERY", 300, [("DELIVERED", 300)]),
        # After a long gap, such as a restart, every step is still recorded at its own time.
        (
            "PLACED",
            9999,
            [("ACCEPTED", 30), ("PREPARING", 60), ("OUT_FOR_DELIVERY", 180), ("DELIVERED", 300)],
        ),
        ("DELIVERED", 9999, []),
        ("CANCELLED", 9999, []),
        ("PLACED", -5, []),
    ],
)
def test_due_transitions(status, elapsed, expected):
    found = due_transitions(status, START, START, after(elapsed), STAGES)
    assert found == [(name, after(seconds)) for name, seconds in expected]


def test_history_stays_in_order_when_the_stages_are_shortened():
    found = due_transitions("ACCEPTED", START, after(30), after(40), (5, 10, 15, 20))
    assert [time for _, time in found] == [after(30)] * 3


@pytest.mark.parametrize(
    ("status", "allowed"),
    [
        ("PLACED", True), ("ACCEPTED", True), ("PREPARING", True),
        ("OUT_FOR_DELIVERY", False), ("DELIVERED", False), ("CANCELLED", False),
    ],
)
def test_when_cancelling_is_allowed(status, allowed):
    assert can_cancel(status) is allowed


def test_stage_setting_is_read_from_text():
    assert Settings(database_url="x", simulator_stage_seconds="1, 2,3,4").simulator_stage_seconds == (
        1, 2, 3, 4,
    )


@pytest.mark.parametrize("value", ["1,2,3", "1,2,3,4,5", "4,3,2,1", "0,1,2,3", "1,1,2,3", "a,b,c,d"])
def test_bad_stage_settings_are_refused(value):
    with pytest.raises(ValidationError):
        Settings(database_url="x", simulator_stage_seconds=value)


@pytest.mark.parametrize(
    "body",
    [
        {}, {"confirmation_id": None}, {"confirmation_id": ""}, {"confirmation_id": "x" * 201},
        {"confirmation_id": "x", "approvals": ["everything"]},
        {"confirmation_id": "x", "total": 1}, {"confirmation_id": "x", "user_id": "y"},
    ],
    ids=str,
)
def test_invalid_placements_are_rejected(body):
    with pytest.raises(ValidationError):
        PlaceOrder(**body)


def test_invalid_previews_are_rejected():
    for body in ({"max_total": 0}, {"total": 5}, {"max_total": True}):
        with pytest.raises(ValidationError):
            PreviewRequest(**body)
