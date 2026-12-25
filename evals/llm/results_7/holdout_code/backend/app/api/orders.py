import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from sqlalchemy.exc import OperationalError

from app.auth.dependencies import BearerToken, CurrentUser
from app.auth.tokens import InvalidToken, read_token
from app.db import DbSession, new_session
from app.order_feed import order_feed
from app.schemas.order import (
    OrderOut,
    OrderPage,
    OrderPageRequest,
    PlaceOrder,
    PreviewOut,
    PreviewRequest,
)
from app.services import orders

router = APIRouter(prefix="/api/orders", tags=["orders"])

# Also a sign of life for the browser, and how soon a change made by another process is noticed
KEEP_ALIVE_SECONDS = 10
FINISHED = ("DELIVERED", "CANCELLED")


@router.post("/preview")
def preview_order(
    request: PreviewRequest, response: Response, user: CurrentUser, session: DbSession
) -> PreviewOut:
    response.headers["Cache-Control"] = "no-store"
    return orders.preview_order(session, user.id, request)


@router.post("", status_code=status.HTTP_201_CREATED)
def place_order(request: PlaceOrder, user: CurrentUser, session: DbSession) -> OrderOut:
    return orders.place_order(session, user.id, request)


@router.get("")
def list_orders(
    page: Annotated[OrderPageRequest, Query()], user: CurrentUser, session: DbSession
) -> OrderPage:
    return orders.list_orders(session, user.id, page)


def _read_live(user_id: uuid.UUID, known: list[uuid.UUID]) -> tuple[list[OrderOut], datetime | None]:
    with new_session() as session:
        return orders.live_orders(session, user_id, known)


@router.get("/events")
async def order_events(user: CurrentUser, token: BearerToken, session: DbSession) -> StreamingResponse:
    """Server-sent events while the user has orders that are not finished.

    {"type": "orders", "orders": [...]} has every such order first, and then each one that changed,
    at the moment it changes. {"type": "end"} means that no order is moving any more.
    """
    user_id = user.id
    # A stream can stay open for minutes, so it must not hold a database connection.
    session.close()
    if not order_feed.has_room(user_id):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many open order streams for this user"
        )

    async def lines() -> AsyncIterator[str]:
        sent: dict[uuid.UUID, str] = {}
        with order_feed.watching(user_id) as changed:
            while not order_feed.closing:
                changed.clear()  # Before reading, so that a change during it is not missed.
                moving = [key for key, state in sent.items() if state not in FINISHED]
                try:
                    read_token(token)  # The stream ends with the session it belongs to.
                    found, next_change = await run_in_threadpool(_read_live, user_id, moving)
                except (InvalidToken, OperationalError):
                    return  # The browser asks again, and then gets the proper error.
                news = [order for order in found if sent.get(order.id) != order.status]
                sent |= {order.id: order.status for order in news}
                if news:
                    shown = [order.model_dump(mode="json") for order in news]
                    data = json.dumps({"type": "orders", "orders": shown}, ensure_ascii=False)
                    yield f"data: {data}\n\n"
                else:
                    yield ": still here\n\n"
                if next_change is None:
                    yield 'data: {"type": "end"}\n\n'
                    return
                wait = (next_change - datetime.now(UTC)).total_seconds() + 0.02
                try:
                    await asyncio.wait_for(changed.wait(), min(max(wait, 0.02), KEEP_ALIVE_SECONDS))
                except TimeoutError:
                    pass

    return StreamingResponse(
        lines(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get("/{order_id}")
def track_order(order_id: str, user: CurrentUser, session: DbSession) -> OrderOut:
    return orders.track_order(session, user.id, order_id)


@router.post("/{order_id}/cancel")
def cancel_order(order_id: str, user: CurrentUser, session: DbSession) -> OrderOut:
    return orders.cancel_order(session, user.id, order_id)
