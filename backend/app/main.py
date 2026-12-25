import logging
import signal
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from typing import Any

import httpx
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from starlette.routing import Route

from app.agent.conversation import ConversationStore
from app.agent.genie import Genie
from app.agent.providers import build_llm
from app.api import auth, cart, catalog, chat, memory, orders, profile, session
from app.config import get_agent_settings, get_auth_settings, get_settings
from app.db import new_session
from app.mcp_server.server import mcp_endpoint, running_mcp_app
from app.models import Restaurant
from app.order_feed import order_feed
from app.protection import BodyLimit, SecurityHeaders
from app.services.errors import NotFound, Refused
from app.web import WebApp

logger = logging.getLogger(__name__)


@contextmanager
def _streams_end_on_shutdown() -> Iterator[None]:
    """The server waits for open connections before it stops, so tell the order streams to end."""
    order_feed.closing = False
    if threading.current_thread() is not threading.main_thread():
        yield  # Only the main thread may handle signals. This is the case in tests.
        return
    previous = {number: signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)}

    def stop(number: int, frame: Any) -> None:
        order_feed.close()
        if callable(previous[number]):
            previous[number](number, frame)

    for number in previous:
        signal.signal(number, stop)
    try:
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[dict[str, Any]]:
    # Refuse to start with missing or unsafe configuration.
    get_settings()
    get_auth_settings()
    settings = get_agent_settings()
    with _streams_end_on_shutdown():
        async with running_mcp_app() as mcp_app, httpx.AsyncClient() as http:
            genie = Genie(
                build_llm(settings, http),
                settings.mcp_url,
                settings.llm_context_tokens,
                settings.llm_timeout_seconds,
                settings.agent_turn_seconds,
            )
            yield {"mcp_app": mcp_app, "genie": genie, "conversations": ConversationStore()}


app = FastAPI(title="Twiggy Genie API", lifespan=lifespan)
app.add_middleware(BodyLimit)
app.add_middleware(WebApp)
app.add_middleware(SecurityHeaders)  # Added last, so it also covers refusals by BodyLimit.
app.include_router(auth.router)
app.include_router(profile.router)
app.include_router(catalog.router)
app.include_router(cart.router)
app.include_router(orders.router)
app.include_router(memory.router)
app.include_router(chat.router)
app.include_router(session.router)
# Both spellings. A redirect from one to the other would lose the token behind an HTTPS proxy.
app.router.routes += [Route(path, endpoint=mcp_endpoint) for path in ("/mcp", "/mcp/")]


@app.exception_handler(NotFound)
async def not_found(_: Request, error: NotFound) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status.HTTP_404_NOT_FOUND)


@app.exception_handler(Refused)
async def refused(_: Request, error: Refused) -> JSONResponse:
    body = {"detail": str(error), "reasons": error.reasons} | error.details
    return JSONResponse(body, status.HTTP_409_CONFLICT)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
    """Like FastAPI's default, but without repeating the input, which may hold a password."""
    detail = [{key: item[key] for key in ("type", "loc", "msg")} for item in error.errors()]
    return JSONResponse({"detail": detail}, status.HTTP_422_UNPROCESSABLE_CONTENT)


@app.exception_handler(OperationalError)
async def database_unavailable(_: Request, error: OperationalError) -> JSONResponse:
    logger.error("The database is unavailable: %s", type(error.orig).__name__)
    return JSONResponse(
        {"detail": "The service is temporarily unavailable. Please try again."},
        status.HTTP_503_SERVICE_UNAVAILABLE,
        {"Retry-After": "5"},
    )


@app.get("/api/live")
def live() -> dict[str, str]:
    """The process is running. Says nothing about the database."""
    return {"status": "ok"}


@app.get("/api/health", responses={503: {"description": "The database is unavailable"}})
def health() -> JSONResponse:
    """Ready for requests: the database answers and has the seeded catalog."""
    try:
        with new_session() as session:
            session.execute(text("SET LOCAL statement_timeout = 2000"))
            ready = session.scalar(select(Restaurant.id).limit(1)) is not None
    except SQLAlchemyError as error:
        logger.error("Not ready: %s", type(error).__name__)
        ready = False
    if ready:
        return JSONResponse({"status": "ok"})
    return JSONResponse({"status": "unavailable"}, status.HTTP_503_SERVICE_UNAVAILABLE)
