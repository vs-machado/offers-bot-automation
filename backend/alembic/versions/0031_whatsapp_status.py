"""Persist opt-in Status feeds and a bounded private candidate buffer."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0031_whatsapp_status"
down_revision = "0030_shopee_debug_runs"
branch_labels = None
depends_on = None


def upgrade():
    """Create Status settings and candidate storage; no feed is enabled by migration."""
    op.create_table(
        "whatsapp_status_feeds",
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
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("settings", JSONB(), nullable=False),
    )
    op.create_table(
        "whatsapp_status_candidates",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dedup_key", sa.String(64), nullable=False),
        sa.Column("offer", JSONB(), nullable=False),
        sa.Column("image", sa.LargeBinary()),
    )
    op.create_index(
        "ix_wa_status_candidate_source",
        "whatsapp_status_candidates",
        ["user_id", "source_at"],
    )
    op.create_index(
        "ix_whatsapp_status_candidates_expires_at",
        "whatsapp_status_candidates",
        ["expires_at"],
    )


def downgrade():
    """Remove Status settings and private candidates, preserving delivery audit."""
    op.drop_table("whatsapp_status_candidates")
    op.drop_table("whatsapp_status_feeds")
