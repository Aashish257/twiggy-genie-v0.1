"""What Genie remembers about one user's chat, and how it fits into the model's context."""

import secrets
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from app.agent.limits import Limits
from app.agent.llm import LLMError, Message

MAX_REMEMBERED_TURNS = 8
MAX_REMEMBERED_DISHES = 200
MAX_LOGGED = 30


@dataclass
class Pending:
    """An order the user has been shown but has not agreed to yet."""

    confirmation_id: str
    total: int
    approvals_needed: list[str]
    # What the user was shown, without the confirmation ID
    preview: dict[str, Any] = field(default_factory=dict)
    # Names the exact question on the user's screen. A new question gets a new one, so an old
    # button cannot answer it. It is not a secret and cannot place an order by itself.
    ref: str = field(default_factory=lambda: secrets.token_hex(8))
    # Set once the user has been asked, separately, about the approvals.
    approvals_asked: list[str] = field(default_factory=list)
    # A placement was sent but no answer arrived, so it may have gone through.
    uncertain: bool = False


@dataclass(frozen=True)
class Exchange:
    """A message and its answer, kept so that a browser can show the chat again."""

    request_id: str
    message: str
    reply: dict[str, Any]


@dataclass
class Listing:
    """A search or menu of which the user has seen a part, for "show me more"."""

    tool: str
    arguments: dict[str, Any]
    limits: Limits  # those it was made under
    alternatives: str = ""  # the dish that was not found, if these are others instead
    only_meat: bool = False


@dataclass
class Conversation:
    turns: list[tuple[str, str]] = field(default_factory=list)
    limits: Limits = field(default_factory=Limits)
    # The limit that the cart had saved. If it is gone, the user emptied the cart in the app.
    saved_total: int | None = None
    # Dishes that tools have returned. The model may only use these IDs.
    dishes: dict[str, str] = field(default_factory=dict)
    restaurants: set[str] = field(default_factory=set)
    # The catalog's own facts about those dishes, by ID: name and allergens
    facts: dict[str, dict[str, Any]] = field(default_factory=dict)
    shown: list[str] = field(default_factory=list)  # the IDs last shown to the user
    searches: list[str] = field(default_factory=list)  # what was searched for, first to last
    # The dishes the user has named themselves, first to last, for "the first dish I asked about"
    asked: list[str] = field(default_factory=list)
    # The dishes on the user's screen, in the order of the cards or the order, for "the second one"
    offered: list[dict[str, Any]] = field(default_factory=list)
    offered_now: bool = False  # the last answer showed dishes to choose from
    cards: list[dict[str, Any]] = field(default_factory=list)  # those dishes with their restaurants
    # What the dishes on the screen were taken from, and which of them have been shown
    listings: list[Listing] = field(default_factory=list)
    listed: set[str] = field(default_factory=set)
    focus: dict[str, Any] | None = None  # the one dish the last answer was about, for "2 of those"
    missing: list[str] = field(default_factory=list)  # why something was not found, for "why not?"
    # What the last answer could not find within the user's limits
    beyond_limits: str | None = None
    ordered_items: list[tuple[str, int]] = field(default_factory=list)  # of the latest order
    ordered_minutes: int | None = None  # the delivery time shown with the latest order
    # A stated allergy or diet could not be saved yet. Nothing may be ordered until it is.
    place: str | None = None  # the last restaurant in the cart, for "from the same place"
    unsaved: bool = False
    last_shown: list[str] = field(default_factory=list)
    # Every amount in a tool result. The model may repeat these, but not its own guesses.
    amounts: set[int] = field(default_factory=set)
    orders: list[str] = field(default_factory=list)
    # The dishes of the latest order, with what the catalog listed when it was confirmed
    ordered: list[dict[str, Any]] = field(default_factory=list)
    pending: Pending | None = None
    just_ordered: bool = False
    # The last turn needed a new cart, so the user has been asked about it.
    new_cart_offered: bool = False
    # How many of the only dish were in the cart when the user asked to swap it
    swap_quantity: int | None = None
    # The dish and its number that a swap took out, for "put that back"
    swapped_out: tuple[str, int] | None = None
    # The dishes asked about side by side, in the user's order, for "the middle one"
    group: list[str] = field(default_factory=list)
    # The usual order did not fit the user's limit. If they lift it, it is wanted again.
    wants_usual: bool = False
    # The last answer named what the user orders most, for "one of that".
    told_usual: bool = False
    # The restaurant that the user named last (name and ID), and every dish that has been in the cart
    named_place: tuple[str, str] | None = None
    had: set[str] = field(default_factory=set)
    # The dish and count of "2 fit into your ₹200", for "that many".
    fits: tuple[str, int] | None = None
    # A restaurant and the dishes that it sells of those asked about, for "all three".
    sold: tuple[str, list[str]] | None = None
    # The last answer said a dish was missing and offered others.
    alternatives_offered: bool = False
    busy: bool = False
    running: str | None = None  # the request ID of the message being answered
    log: list[Exchange] = field(default_factory=list)
    last_used: float = field(default_factory=time.monotonic)

    def remember(self, message: str, reply: str) -> None:
        self.turns = [*self.turns, (message, reply)][-MAX_REMEMBERED_TURNS:]

    def answered(self, exchange: Exchange) -> None:
        self.log = [*self.log, exchange][-MAX_LOGGED:]

    def saw_dishes(self, lines: dict[str, str], dishes: list[dict[str, Any]]) -> None:
        self.dishes |= lines
        self.facts |= {
            dish["id"]: {"name": dish["name"], "allergens": dish["allergens"]} for dish in dishes
        }
        for dish_id in list(self.dishes)[:-MAX_REMEMBERED_DISHES]:
            del self.dishes[dish_id]
            self.facts.pop(dish_id, None)
        self.shown = list(lines)[:6]
        self.last_shown = list(lines.values())[:6]


class ConversationStore:
    """One conversation per user, in memory.

    After a restart a chat starts again. That is safe: carts and orders are in the database, and
    an order that was waiting for a yes has to be shown again.
    """

    def __init__(self, max_conversations: int = 1000, idle_seconds: float = 2 * 3600) -> None:
        self._max, self._idle = max_conversations, idle_seconds
        self._by_user: dict[uuid.UUID, Conversation] = {}

    def get(self, user_id: uuid.UUID) -> Conversation:
        now = time.monotonic()
        found = self._by_user.pop(user_id, None)
        if found is None or (not found.busy and now - found.last_used > self._idle):
            found = Conversation()
            self._make_room()
        found.last_used = now
        self._by_user[user_id] = found  # Moves it to the end, so the first is the oldest.
        return found

    def forget(self, user_id: uuid.UUID) -> None:
        self._by_user.pop(user_id, None)

    def _make_room(self) -> None:
        while len(self._by_user) >= self._max:
            idle = (key for key, value in self._by_user.items() if not value.busy)
            oldest = next(idle, None)
            if oldest is None:
                return
            del self._by_user[oldest]


_REMOVED = "(older result removed to save space)"


def estimated_tokens(text: str) -> int:
    """Deliberately high: real text averages more than three characters for each token."""
    return len(text) // 3 + 8


def _size(message: Message) -> int:
    calls = "".join(f"{call.name}{call.arguments}" for call in message.tool_calls)
    return estimated_tokens(message.content + calls)


def fit(
    system: Message, history: Sequence[Message], current: Sequence[Message], budget: int
) -> list[Message]:
    """Drop the oldest chat first, then the oldest tool results of this turn.

    The system message, the user's message and the newest result always stay.
    """
    history, current = list(history), list(current)
    used = sum(map(_size, [system, *history, *current]))
    while used > budget and history:
        used -= _size(history.pop(0))
    results = [index for index, message in enumerate(current) if message.role == "tool"]
    for index in results[:-1]:
        if used <= budget:
            break
        shorter = replace(current[index], content=_REMOVED)
        used -= _size(current[index]) - _size(shorter)
        current[index] = shorter
    if used > budget:
        raise LLMError("the conversation does not fit into the context")
    return [system, *history, *current]
