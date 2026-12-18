"""Add opt-in WhatsApp source diagnostics."""

import sqlalchemy as sa
from alembic import op

revision = "0033_whatsapp_source_debug"
down_revision = "0032_status_image_edits"
branch_labels = None
depends_on = None


def upgrade():
    """Store one bounded diagnostic feed for each opted-in tenant."""
    op.create_table(
        "whatsapp_sources",
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "connection_id",
            sa.Integer(),
            sa.ForeignKey("whatsapp_connections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("group_id", sa.String(100), primary_key=True),
        sa.Column("group_name", sa.String(150), nullable=False),
        sa.Column("enabled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reports", sa.JSON(), nullable=False),
        sa.Column("telegram_seen", sa.JSON(), nullable=False),
        sa.Column("allowed_terms", sa.JSON(), nullable=False),
        sa.Column("blocked_terms", sa.JSON(), nullable=False),
        sa.Column("mode", sa.String(12), nullable=False),
        sa.Column("revision", sa.String(32), nullable=False),
    )
    op.create_table(
        "whatsapp_source_events",
        sa.Column("user_id", sa.Integer(), primary_key=True),
        sa.Column("group_id", sa.String(100), primary_key=True),
        sa.Column("identity", sa.String(64), primary_key=True),
        sa.Column("revision", sa.String(32), nullable=False),
        sa.Column("body", sa.Text()),
        sa.Column("media_path", sa.String(900)),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["user_id", "group_id"],
            ["whatsapp_sources.user_id", "whatsapp_sources.group_id"],
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_whatsapp_source_events_due",
        "whatsapp_source_events",
        ["claimed_at", "received_at"],
    )
    op.create_index(
        "ix_whatsapp_source_events_received", "whatsapp_source_events", ["received_at"]
    )


def downgrade():
    """Remove diagnostics without altering sessions or deliveries."""
    op.drop_table("whatsapp_source_events")
    op.drop_table("whatsapp_sources")
