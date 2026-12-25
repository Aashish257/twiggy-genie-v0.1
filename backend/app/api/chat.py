import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.agent.conversation import Conversation, ConversationStore, Exchange
from app.agent import names
from app.agent.genie import ApplyRules, Emit, Genie, RecentOrders
from app.auth import rate_limit
from app.auth.dependencies import BearerToken, CurrentUser
from app.config import get_agent_settings
from app.db import DbSession, new_session
from app.schemas.chat import ChatMessage, ChatReply, ChatState
from app.schemas.memory import MemoryOut
from app.schemas.order import OrderPageRequest
from app.schemas.user import ProfileOut
from app.services import memory, orders, safety, usage, users
from app.services.errors import Refused
from app.services.safety import SafetyCheck

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["chat"])

KEEP_ALIVE_SECONDS = 10
# The event loop only keeps weak references to tasks.
_tasks: set[asyncio.Task[ChatReply]] = set()


def _start(
    body: ChatMessage,
    request: Request,
    user: CurrentUser,
    token: BearerToken,
    session: DbSession,
    emit: Emit | None = None,
) -> asyncio.Task[ChatReply] | ChatReply:
    """Start answering, or return the earlier answer if this request was already answered.

    The work is a separate task, so it always finishes, even if the browser goes away. Stopping
    halfway could leave an order placed without anybody being told.
    """
    user_id = user.id
    profile = ProfileOut.model_validate(users.get_profile(session, user_id))
    remembered = memory.read(session, user_id) if profile.remember_orders else None
    known = names.read(session)
    # Do not hold a database connection while the language model works.
    session.close()

    genie: Genie = request.state.genie
    conversations: ConversationStore = request.state.conversations
    chat = conversations.get(user_id)
    request_id = body.request_id or str(uuid.uuid4())
    for exchange in chat.log:
        if exchange.request_id == request_id:
            return ChatReply.model_validate(exchange.reply)
    if not rate_limit.chat_messages.allow(str(user_id)):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "You are sending messages very quickly. Please wait a moment.",
            {"Retry-After": "10"},
        )
    settings = get_agent_settings()
    # A confirmation, tracking and cancelling need no model, so they always go through.
    free = body.confirms or Genie.command_for(chat, body.message)
    limited = settings.cloud_providers and settings.chat_messages_per_day and not free
    if limited and not chat.busy and not usage.take(f"chat {user_id}", settings.chat_messages_per_day):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "You have used all your messages to Genie for today. You can write again after "
            f"{usage.next_day_in_india()} Indian time. Your cart and orders are still here.",
        )
    if chat.busy:
        # Not queued: a "yes" sent early would agree to an order nobody has seen yet.
        raise Refused("Genie is still answering your last message.", ["chat_busy"])
    chat.busy, chat.running = True, request_id

    async def apply_rules(**stated: Any) -> SafetyCheck:
        return await run_in_threadpool(safety.apply_rules, user_id, **stated)

    def read_orders() -> list[dict[str, Any]]:
        with new_session() as fresh:
            page = orders.list_orders(fresh, user_id, OrderPageRequest(limit=5))
            fresh.commit()
        return [order.model_dump(mode="json") for order in page.items]

    async def recent_orders() -> list[dict[str, Any]]:
        return await run_in_threadpool(read_orders)

    task = asyncio.create_task(
        _answer(
            genie, chat, profile, token, body, request_id, emit, apply_rules, remembered, recent_orders, known
        )
    )
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return task


async def _answer(
    genie: Genie,
    chat: Conversation,
    profile: ProfileOut,
    token: str,
    body: ChatMessage,
    request_id: str,
    emit: Emit | None,
    apply_rules: ApplyRules,
    remembered: MemoryOut | None,
    recent_orders: RecentOrders,
    known: names.Names,
) -> ChatReply:
    try:
        answer = await genie.answer(
            chat,
            profile,
            token,
            body.message,
            apply_rules,
            confirms=body.confirms,
            review=body.review_order,
            remembered=remembered,
            recent_orders=recent_orders,
            names=known,
            emit=emit,
        )
        reply = ChatReply.model_validate(answer)
        chat.answered(Exchange(request_id, body.message, reply.model_dump(mode="json")))
        return reply
    finally:
        chat.busy, chat.running = False, None


@router.post("")
async def send_message(
    body: ChatMessage, request: Request, user: CurrentUser, token: BearerToken, session: DbSession
) -> ChatReply:
    started = _start(body, request, user, token, session)
    return started if isinstance(started, ChatReply) else await asyncio.shield(started)


@router.post("/stream")
async def stream_message(
    body: ChatMessage, request: Request, user: CurrentUser, token: BearerToken, session: DbSession
) -> StreamingResponse:
    """Server-sent events: tool (started or done), draft (the text so far), then done or failed.

    A draft can still change or be withdrawn. Only the reply in the done event counts.
    """
    events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    started = _start(body, request, user, token, session, events.put_nowait)

    def finish(task: asyncio.Task[ChatReply]) -> None:
        if task.cancelled() or task.exception():
            logger.error("A chat message failed", exc_info=None if task.cancelled() else task.exception())
            events.put_nowait({"type": "failed"})
        else:
            events.put_nowait({"type": "done", "reply": task.result().model_dump(mode="json")})

    if isinstance(started, ChatReply):
        events.put_nowait({"type": "done", "reply": started.model_dump(mode="json")})
    else:
        started.add_done_callback(finish)

    async def lines() -> AsyncIterator[str]:
        while True:
            try:
                event = await asyncio.wait_for(events.get(), KEEP_ALIVE_SECONDS)
            except TimeoutError:
                yield ": still working\n\n"
                continue
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
            if event["type"] in ("done", "failed"):
                return

    return StreamingResponse(
        lines(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


_COMPANIES = {"gemini": "Google Gemini", "groq": "Groq"}


@router.get("")
async def read_conversation(request: Request, user: CurrentUser) -> ChatState:
    """The chat so far. After a lost connection, this tells whether a message was answered."""
    chat = request.state.conversations.get(user.id)
    return ChatState.model_validate(
        {
            "running": chat.running,
            "exchanges": chat.log,
            "cloud": [_COMPANIES[name] for name in get_agent_settings().cloud_providers],
        }, from_attributes=True
    )


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def forget_conversation(request: Request, user: CurrentUser) -> None:
    """Start a new chat. The cart and orders stay."""
    request.state.conversations.forget(user.id)
