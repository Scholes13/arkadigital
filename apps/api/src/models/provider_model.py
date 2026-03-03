from datetime import datetime
from typing import Optional

from sqlalchemy import Float, Integer, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from shared.db.base import Base


class ProviderModel(Base):
    __tablename__ = "provider_models"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(255), nullable=False)
    model_name: Mapped[str] = mapped_column(
        String(255), nullable=False, unique=True
    )
    supported_modes: Mapped[Optional[list]] = mapped_column(JSON, default=[])
    max_duration: Mapped[int] = mapped_column(Integer, default=10)
    max_resolution: Mapped[str] = mapped_column(String(255), default="1080p")
    quality_score: Mapped[int] = mapped_column(Integer, default=5)
    cost_per_second: Mapped[float] = mapped_column(Float, default=0.1)
    best_for: Mapped[Optional[list]] = mapped_column(JSON, default=[])
    access_layers: Mapped[Optional[list]] = mapped_column(JSON, default=[])
    web_url: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    oauth_provider: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        onupdate=func.now()
    )

    def __repr__(self) -> str:
        return f"<ProviderModel(id={self.id}, provider={self.provider!r}, model_name={self.model_name!r})>"
