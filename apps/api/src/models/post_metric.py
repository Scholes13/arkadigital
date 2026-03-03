import datetime as dt
from typing import Optional

from sqlalchemy import Date, ForeignKey, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.db.base import Base


class PostMetric(Base):
    __tablename__ = "post_metrics"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    post_id: Mapped[str] = mapped_column(String(255), nullable=False)
    platform: Mapped[str] = mapped_column(String(255), nullable=False)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id"), nullable=False
    )
    views: Mapped[int] = mapped_column(Integer, default=0)
    likes: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)
    shares: Mapped[int] = mapped_column(Integer, default=0)
    caption: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    hashtags: Mapped[Optional[list]] = mapped_column(JSON, default=[])
    posted_at: Mapped[Optional[dt.datetime]] = mapped_column(nullable=True)
    tracked_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    created_at: Mapped[Optional[dt.datetime]] = mapped_column(
        server_default=func.now()
    )

    account = relationship("Account", back_populates="post_metrics")

    def __repr__(self) -> str:
        return f"<PostMetric(id={self.id}, post_id={self.post_id!r}, platform={self.platform!r})>"
