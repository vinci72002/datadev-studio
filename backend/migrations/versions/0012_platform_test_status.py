"""Persist the most recent connection-test status."""

from alembic import op
import sqlalchemy as sa

revision = "0012_platform_test_status"
down_revision = "0011_bytebase_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("platform_connections", sa.Column("test_status", sa.String(20)))


def downgrade() -> None:
    op.drop_column("platform_connections", "test_status")
