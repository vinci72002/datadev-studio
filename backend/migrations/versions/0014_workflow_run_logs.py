"""Persist DolphinScheduler workflow and task runs."""

import sqlalchemy as sa
from alembic import op

revision = "0014_workflow_run_logs"
down_revision = "0013_dolphinscheduler_submission"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workflow_runs",
        sa.Column("plan_id", sa.Uuid(), sa.ForeignKey("deployment_plans.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("details", sa.JSON(), nullable=False),
    )
    op.create_table(
        "task_runs",
        sa.Column("plan_id", sa.Uuid(), primary_key=True),
        sa.Column("run_id", sa.BigInteger(), primary_key=True),
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["plan_id", "run_id"], ["workflow_runs.plan_id", "workflow_runs.id"], ondelete="CASCADE"),
    )
    op.create_table(
        "task_run_logs",
        sa.Column("plan_id", sa.Uuid(), primary_key=True),
        sa.Column("run_id", sa.BigInteger(), primary_key=True),
        sa.Column("task_id", sa.BigInteger(), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("line_count", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Text(), nullable=False),
        sa.Column("complete", sa.Boolean(), nullable=False),
        sa.Column("private_block", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["plan_id", "run_id", "task_id"], ["task_runs.plan_id", "task_runs.run_id", "task_runs.id"], ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    op.drop_table("task_run_logs")
    op.drop_table("task_runs")
    op.drop_table("workflow_runs")
