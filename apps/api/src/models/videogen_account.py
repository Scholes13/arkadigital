from datetime import datetime
from typing import Optional

from sqlalchemy import Float, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.db.base import Base


class VideoGenAccount(Base):
    __tablename__ = "videogen_accounts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(255), nullable=False)
    aggregator: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    access_layer: Mapped[str] = mapped_column(String(255), nullable=False)
    account_type: Mapped[str] = mapped_column(String(255), nullable=False)
    account_name: Mapped[str] = mapped_column(String(255), nullable=False)
    credentials_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    session_data: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    session_expires_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    credit_balance: Mapped[float] = mapped_column(Float, default=0.0)
    credit_unit: Mapped[str] = mapped_column(String(255), default="usd")
    daily_limit: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    daily_used: Mapped[float] = mapped_column(Float, default=0.0)
    monthly_limit: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    monthly_used: Mapped[float] = mapped_column(Float, default=0.0)
    subscription_plan: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True
    )
    models_available: Mapped[Optional[list]] = mapped_column(JSON, default=[])
    quality_tier: Mapped[str] = mapped_column(String(255), default="standard")
    priority: Mapped[int] = mapped_column(Integer, default=10)
    status: Mapped[str] = mapped_column(String(255), default="active")
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(
        server_default=func.now()
    )

    usage_logs = relationship("VideoGenUsageLog", back_populates="account")

    def __repr__(self) -> str:
        return (
            f"<VideoGenAccount(id={self.id}, provider={self.provider!r}, "
            f"account_name={self.account_name!r})>"
        )
