from datetime import datetime
from typing import Optional

from sqlalchemy import ForeignKey, JSON, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.db.base import Base


class ContentRun(Base):
    __tablename__ = "content_runs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    lane: Mapped[str] = mapped_column(String(255), nullable=False)
    niche_id: Mapped[Optional[int]] = mapped_column(ForeignKey("niches.id"), nullable=True)
    niche_key: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    account_id: Mapped[Optional[int]] = mapped_column(ForeignKey("accounts.id"), nullable=True)
    topic_input: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(255), default="planned")
    current_stage: Mapped[str] = mapped_column(String(255), default="planned")
    revision_count: Mapped[int] = mapped_column(Integer, default=0)
    max_revisions: Mapped[int] = mapped_column(Integer, default=2)
    prompt_package_json: Mapped[Optional[dict]] = mapped_column(JSON, default=dict)
    review_report_json: Mapped[Optional[dict]] = mapped_column(JSON, default=dict)
    video_asset_uri: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    thumbnail_asset_uri: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    transcript_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    publish_target: Mapped[str] = mapped_column(String(255), default="youtube")
    publish_status: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    publish_video_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    publish_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(server_default=func.now())
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        server_default=func.now(),
        onupdate=func.now(),
    )

    niche = relationship("Niche", back_populates="content_runs")
    account = relationship("Account", back_populates="content_runs")

    def __repr__(self) -> str:
        return (
            f"<ContentRun(id={self.id}, lane={self.lane!r}, status={self.status!r}, "
            f"topic_input={self.topic_input!r})>"
        )
