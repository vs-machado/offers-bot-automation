"""Private Status settings and short-lived source media."""

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, LargeBinary, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.db.base import Base


class WhatsAppStatusFeed(Base):
    __tablename__ = "whatsapp_status_feeds"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    connection_id: Mapped[int | None] = mapped_column(
        ForeignKey("whatsapp_connections.id", ondelete="CASCADE")
    )
    enabled: Mapped[bool]
    settings: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))


class WhatsAppStatusCandidate(Base):
    __tablename__ = "whatsapp_status_candidates"
    __table_args__ = (Index("ix_wa_status_candidate_source", "user_id", "source_at"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    source_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    dedup_key: Mapped[str] = mapped_column(String(64))
    offer: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    image: Mapped[bytes | None] = mapped_column(LargeBinary)
