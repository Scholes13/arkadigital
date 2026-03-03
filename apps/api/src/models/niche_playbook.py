from datetime import datetime
from typing import Optional

from sqlalchemy import ForeignKey, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.db.base import Base


class NichePlaybook(Base):
    __tablename__ = "niche_playbooks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    niche_id: Mapped[int] = mapped_column(
        ForeignKey("niches.id"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String(255), nullable=False)
    top_hashtags: Mapped[Optional[list]] = mapped_column(JSON, default=[])
    best_times: Mapped[Optional[list]] = mapped_column(JSON, default=[])
    caption_patterns: Mapped[Optional[list]] = mapped_column(JSON, default=[])
    content_scores: Mapped[Optional[dict]] = mapped_column(JSON, default={})
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        onupdate=func.now()
    )

    niche = relationship("Niche", back_populates="playbooks")

    def __repr__(self) -> str:
        return f"<NichePlaybook(id={self.id}, niche_id={self.niche_id}, platform={self.platform!r})>"
