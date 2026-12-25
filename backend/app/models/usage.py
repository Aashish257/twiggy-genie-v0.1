from datetime import date

from sqlalchemy import CheckConstraint, Date, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DailyUsage(Base):
    """How often something limited was used on one day: a cloud model, or the chat by one user."""

    __tablename__ = "daily_usage"
    __table_args__ = (CheckConstraint("used > 0", name="used"),)

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    subject: Mapped[str] = mapped_column(Text, primary_key=True)
    used: Mapped[int]
