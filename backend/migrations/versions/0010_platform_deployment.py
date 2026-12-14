"""Persist reusable platform connections and deployment previews."""

import sqlalchemy as sa
from alembic import op

revision = "0010_platform_deployment"
down_revision = "0009_project_code"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "platform_connections",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("environment", sa.String(80), nullable=False),
        sa.Column("api_url", sa.String(500), nullable=False),
        sa.Column("credential", sa.Text()),
    )
    op.create_table(
        "deployment_plans",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("plan", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_deployment_plans_project_id", "deployment_plans", ["project_id"])


def downgrade() -> None:
    op.drop_table("deployment_plans")
    op.drop_table("platform_connections")
