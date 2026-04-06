from datetime import datetime
from typing import Optional

from sqlalchemy import ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.db.base import Base


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(255), nullable=False)
    username: Mapped[str] = mapped_column(String(255), nullable=False)
    credentials_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    niche_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("niches.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(255), default="active")
    created_at: Mapped[Optional[datetime]] = mapped_column(
        server_default=func.now()
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        onupdate=func.now()
    )

    niche = relationship("Niche", back_populates="accounts")
    post_metrics = relationship("PostMetric", back_populates="account")
    jobs = relationship("Job", back_populates="account")
    content_runs = relationship("ContentRun", back_populates="account")

    def __repr__(self) -> str:
        return f"<Account(id={self.id}, platform={self.platform!r}, username={self.username!r})>"
