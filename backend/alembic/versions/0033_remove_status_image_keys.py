"""Retain legacy credentials while moving consent to a separate config type."""

revision = "0033_remove_status_image_keys"
down_revision = "0032_status_image_edits"
branch_labels = None
depends_on = None


def upgrade():
    """Leave legacy records untouched; the application no longer reads them."""


def downgrade():
    """Leave both legacy records and new consent untouched."""
