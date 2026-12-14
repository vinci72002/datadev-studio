"""Store DolphinScheduler submission results."""

from alembic import op
import sqlalchemy as sa

revision = "0013_dolphinscheduler_submission"
down_revision = "0012_platform_test_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("deployment_plans", sa.Column("dolphinscheduler_submission", sa.JSON()))


def downgrade() -> None:
    op.drop_column("deployment_plans", "dolphinscheduler_submission")
