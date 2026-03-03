from datetime import datetime
from typing import Optional

from sqlalchemy import Float, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.db.base import Base


class Trending(Base):
    __tablename__ = "trending"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(255), nullable=False)
    niche_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("niches.id"), nullable=True
    )
    hashtag: Mapped[str] = mapped_column(String(255), nullable=False)
    velocity_score: Mapped[float] = mapped_column(Float, default=0.0)
    detected_at: Mapped[Optional[datetime]] = mapped_column(
        server_default=func.now()
    )

    niche = relationship("Niche", back_populates="trending")

    def __repr__(self) -> str:
        return f"<Trending(id={self.id}, hashtag={self.hashtag!r}, velocity_score={self.velocity_score})>"
