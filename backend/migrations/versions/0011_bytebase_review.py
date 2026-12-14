"""Store Bytebase review references on saved previews."""

import sqlalchemy as sa
from alembic import op

revision = "0011_bytebase_review"
down_revision = "0010_platform_deployment"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("deployment_plans", sa.Column("bytebase_review", sa.JSON()))


def downgrade() -> None:
    op.drop_column("deployment_plans", "bytebase_review")
