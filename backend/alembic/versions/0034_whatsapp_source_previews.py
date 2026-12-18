"""Allow embedded link previews in the short-lived WhatsApp inbox."""

from alembic import op
import sqlalchemy as sa

revision = "0034_whatsapp_source_previews"
down_revision = "0033_whatsapp_source_debug"
branch_labels = None
depends_on = None


def upgrade():
    """Widen the media field while preserving existing file paths."""
    op.alter_column("whatsapp_source_events", "media_path", type_=sa.Text())


def downgrade():
    """Remove queued inline previews before restoring the original path limit."""
    op.execute(
        "UPDATE whatsapp_source_events SET media_path = NULL "
        "WHERE media_path LIKE 'data:image/jpeg;base64,%'"
    )
    op.alter_column("whatsapp_source_events", "media_path", type_=sa.String(900))
