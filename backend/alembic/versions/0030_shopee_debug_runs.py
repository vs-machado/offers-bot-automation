"""Store recent Shopee diagnostic polls separately from live deliveries."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0030_shopee_debug_runs"
down_revision = "0029_shopee_source_receipts"
branch_labels = None
depends_on = None


def upgrade():
    """Create a tenant-scoped history for debug runs."""
    op.create_table(
        "shopee_debug_runs",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("report", JSONB(), nullable=False),
    )
    op.create_index(
        "ix_shopee_debug_runs_user_id", "shopee_debug_runs", ["user_id", "id"]
    )


def downgrade():
    """Remove diagnostic history without touching deliveries or receipts."""
    op.drop_table("shopee_debug_runs")
