"""Remember official Shopee feed observations across worker restarts."""

from alembic import op
import sqlalchemy as sa

revision = "0029_shopee_source_receipts"
down_revision = "0028_x_source_priority"
branch_labels = None
depends_on = None


def upgrade():
    """Create tenant-local dedup receipts for observed product prices."""
    op.create_table(
        "shopee_source_receipts",
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("product_key", sa.String(64), primary_key=True),
        sa.Column("price", sa.Numeric(8, 2), primary_key=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_shopee_source_receipts_observed", "shopee_source_receipts", ["observed_at"]
    )


def downgrade():
    """Remove receipts without altering delivery history."""
    op.drop_table("shopee_source_receipts")
