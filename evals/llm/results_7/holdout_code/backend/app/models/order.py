import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.domain import ALLERGENS, CITIES, DIETS, ORDER_STATUSES
from app.models.base import Base, one_of, subset_of


class Cart(Base):
    """A user's single active cart, with any limits the user set for this request."""

    __tablename__ = "carts"
    __table_args__ = (
        CheckConstraint(one_of("request_diet", DIETS), name="request_diet"),
        CheckConstraint(subset_of("request_allergens", ALLERGENS), name="request_allergens"),
        CheckConstraint("request_max_total > 0", name="request_max_total"),
        UniqueConstraint("id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    # Raised on every cart change so that older order previews become invalid.
    version: Mapped[int] = mapped_column(server_default="1")
    request_diet: Mapped[str | None] = mapped_column(Text)
    request_allergens: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    request_max_total: Mapped[int | None]
    # Allergies the user stated that the catalog does not record. They block ordering.
    request_unverified: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity"),)

    cart_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("carts.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]


class Confirmation(Base):
    """A single-use order preview. Only a hash of its ID is stored."""

    __tablename__ = "confirmations"
    __table_args__ = (
        CheckConstraint("total > 0", name="total"),
        UniqueConstraint("id", "user_id"),
        # The cart must belong to the same user as the confirmation.
        ForeignKeyConstraint(
            ["cart_id", "user_id"], ["carts.id", "carts.user_id"], ondelete="CASCADE"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    user_id: Mapped[uuid.UUID]
    cart_id: Mapped[uuid.UUID] = mapped_column(index=True)
    cart_version: Mapped[int]
    profile_version: Mapped[int]
    content_digest: Mapped[str] = mapped_column(Text)
    total: Mapped[int]
    needs_budget_acknowledgement: Mapped[bool] = mapped_column(server_default="false")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(one_of("status", ORDER_STATUSES), name="status"),
        CheckConstraint("total > 0", name="total"),
        # One order per confirmation, and only for the user it was issued to.
        UniqueConstraint("confirmation_id"),
        ForeignKeyConstraint(
            ["confirmation_id", "user_id"], ["confirmations.id", "confirmations.user_id"]
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    confirmation_id: Mapped[uuid.UUID]
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    status: Mapped[str] = mapped_column(Text, server_default="PLACED")
    total: Mapped[int]
    # Delivery details as they were when the order was placed.
    address: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str] = mapped_column(Text)
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OrderItem(Base):
    """Name and price are copies, so later catalog changes do not alter past orders."""

    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("unit_price > 0", name="unit_price"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    dish_name: Mapped[str] = mapped_column(Text)
    unit_price: Mapped[int]
    quantity: Mapped[int]


class OrderEvent(Base):
    """Status history. Each status can be reached at most once per order."""

    __tablename__ = "order_events"
    __table_args__ = (CheckConstraint(one_of("status", ORDER_STATUSES), name="status"),)

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(Text, primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
