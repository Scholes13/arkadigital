import datetime as dt
from typing import Optional

from sqlalchemy import Date, Float, JSON
from sqlalchemy.orm import Mapped, mapped_column

from shared.db.base import Base


class VideoGenBudget(Base):
    __tablename__ = "videogen_budgets"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    date: Mapped[dt.date] = mapped_column(Date, nullable=False, unique=True)
    budget_total: Mapped[float] = mapped_column(Float, default=0.0)
    budget_spent: Mapped[float] = mapped_column(Float, default=0.0)
    budget_remaining: Mapped[float] = mapped_column(Float, default=0.0)
    alerts_sent: Mapped[Optional[list]] = mapped_column(JSON, default=[])

    def __repr__(self) -> str:
        return (
            f"<VideoGenBudget(id={self.id}, date={self.date}, "
            f"spent={self.budget_spent}, remaining={self.budget_remaining})>"
        )
