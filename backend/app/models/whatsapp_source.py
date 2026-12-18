from datetime import datetime

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.db.base import Base


class WhatsAppSource(Base):
    """An opted-in WhatsApp group and its bounded diagnostic history."""

    __tablename__ = "whatsapp_sources"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("whatsapp_connections.id", ondelete="CASCADE")
    )
    group_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    group_name: Mapped[str] = mapped_column(String(150))
    enabled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reports: Mapped[list[dict]] = mapped_column(JSON, default=list)
    telegram_seen: Mapped[list[dict]] = mapped_column(JSON, default=list)
    allowed_terms: Mapped[list[str]] = mapped_column(JSON, default=list)
    blocked_terms: Mapped[list[str]] = mapped_column(JSON, default=list)
    mode: Mapped[str] = mapped_column(String(12), default="debug")
    revision: Mapped[str] = mapped_column(String(32))


class WhatsAppSourceEvent(Base):
    """Short-lived inbound work, claimed once by the ingestion worker."""

    __tablename__ = "whatsapp_source_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "group_id"],
            ["whatsapp_sources.user_id", "whatsapp_sources.group_id"],
            ondelete="CASCADE",
        ),
        Index("ix_whatsapp_source_events_due", "claimed_at", "received_at"),
        Index("ix_whatsapp_source_events_received", "received_at"),
    )

    user_id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    identity: Mapped[str] = mapped_column(String(64), primary_key=True)
    revision: Mapped[str] = mapped_column(String(32))
    body: Mapped[str | None] = mapped_column(Text)
    media_path: Mapped[str | None] = mapped_column(String(900))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
