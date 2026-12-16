"""Track paid image attempts and temporarily retain exact preview bytes."""

from alembic import op
import sqlalchemy as sa

revision = "0032_status_image_edits"
down_revision = "0031_whatsapp_status"
branch_labels = None
depends_on = None


def upgrade():
    """Add a per-owner ledger; no existing feed gains paid access."""
    op.create_table(
        "whatsapp_status_image_edits",
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("automatic", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("card", sa.LargeBinary()),
    )
    op.create_index(
        "ix_status_image_edits_owner_time",
        "whatsapp_status_image_edits",
        ["user_id", "created_at"],
    )


def downgrade():
    """Remove generated previews and attempt records."""
    op.drop_table("whatsapp_status_image_edits")
