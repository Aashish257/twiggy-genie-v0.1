import uuid
from datetime import datetime

from sqlalchemy import ARRAY, CheckConstraint, DateTime, ForeignKey, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.domain import ALLERGENS, CITIES, DIETS
from app.models.base import Base, one_of, subset_of


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(Text, unique=True)
    # Null for evaluation users, who only ever hold a token and cannot log in.
    password_hash: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (
        CheckConstraint(one_of("city", CITIES), name="city"),
        CheckConstraint(one_of("diet", DIETS), name="diet"),
        CheckConstraint(subset_of("allergens", ALLERGENS), name="allergens"),
        CheckConstraint("default_budget > 0", name="default_budget"),
        CheckConstraint("(lat IS NULL) = (lng IS NULL)", name="coordinates_paired"),
        CheckConstraint("lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180", name="coordinates"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    address: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str] = mapped_column(Text)
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    diet: Mapped[str] = mapped_column(Text)
    allergens: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    default_budget: Mapped[int | None]
    # Order memory is off until the user switches it on. Orders up to remember_from are forgotten.
    remember_orders: Mapped[bool] = mapped_column(server_default="false")
    remember_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Raised on every profile change so that older order previews become invalid.
    version: Mapped[int] = mapped_column(server_default="1")
