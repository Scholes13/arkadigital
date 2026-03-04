from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Float, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from shared.db.base import Base


class AgentMemory(Base):
    """Persistent long-term agent memory stored in PostgreSQL.

    Supports key-value storage with context labels, metadata,
    and optional TTL expiry for semi-persistent entries.
    """

    __tablename__ = "agent_memory"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, server_default=func.now()
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, onupdate=func.now()
    )
    expires_at: Mapped[Optional[float]] = mapped_column(
        Float, nullable=True
    )

    def __repr__(self) -> str:
        return f"<AgentMemory(id={self.id}, key={self.key!r}, context={self.context!r})>"
