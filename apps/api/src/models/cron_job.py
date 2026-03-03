from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from shared.db.base import Base


class CronJob(Base):
    __tablename__ = "cron_jobs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    schedule: Mapped[str] = mapped_column(String(255), nullable=False)
    task_type: Mapped[str] = mapped_column(String(255), nullable=False)
    config: Mapped[Optional[dict]] = mapped_column(JSON, default={})
    last_run: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    next_run: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(String(255), default="active")
    created_at: Mapped[Optional[datetime]] = mapped_column(
        server_default=func.now()
    )

    def __repr__(self) -> str:
        return f"<CronJob(id={self.id}, name={self.name!r}, schedule={self.schedule!r})>"
