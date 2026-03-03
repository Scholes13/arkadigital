from datetime import datetime
from typing import Optional

from sqlalchemy import Float, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.db.base import Base


class VideoGenUsageLog(Base):
    __tablename__ = "videogen_usage_log"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("videogen_accounts.id"), nullable=False
    )
    model_used: Mapped[str] = mapped_column(String(255), nullable=False)
    job_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("jobs.id"), nullable=True
    )
    cost: Mapped[float] = mapped_column(Float, default=0.0)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(255), default="completed")
    created_at: Mapped[Optional[datetime]] = mapped_column(
        server_default=func.now()
    )

    account = relationship("VideoGenAccount", back_populates="usage_logs")
    job = relationship("Job", back_populates="usage_logs")

    def __repr__(self) -> str:
        return (
            f"<VideoGenUsageLog(id={self.id}, account_id={self.account_id}, "
            f"model_used={self.model_used!r})>"
        )
