from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.db.base import Base


class Niche(Base):
    __tablename__ = "niches"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    watchlist_channels: Mapped[Optional[list]] = mapped_column(JSON, default=[])
    keywords: Mapped[Optional[list]] = mapped_column(JSON, default=[])
    posting_schedule: Mapped[Optional[dict]] = mapped_column(JSON, default={})
    settings: Mapped[Optional[dict]] = mapped_column(JSON, default={})
    created_at: Mapped[Optional[datetime]] = mapped_column(
        server_default=func.now()
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        onupdate=func.now()
    )

    accounts = relationship("Account", back_populates="niche")
    jobs = relationship("Job", back_populates="niche")
    content_runs = relationship("ContentRun", back_populates="niche")
    playbooks = relationship("NichePlaybook", back_populates="niche")
    trending = relationship("Trending", back_populates="niche")

    def __repr__(self) -> str:
        return f"<Niche(id={self.id}, name={self.name!r})>"
