"""Store run log diagnoses and AI usage."""

import sqlalchemy as sa
from alembic import op

revision = "0015_ai_diagnoses"
down_revision = "0014_workflow_run_logs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_diagnoses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("workflow_run_id", sa.BigInteger(), nullable=False),
        sa.Column("task_run_id", sa.BigInteger(), nullable=False),
        sa.Column("log_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("model", sa.String(255), nullable=False),
        sa.Column("result", sa.JSON()),
        sa.Column("error", sa.String(500)),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["plan_id", "workflow_run_id", "task_run_id"],
                                ["task_runs.plan_id", "task_runs.run_id", "task_runs.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_ai_diagnoses_task_history", "ai_diagnoses",
                    ["plan_id", "workflow_run_id", "task_run_id", "created_at"])


def downgrade() -> None:
    op.drop_table("ai_diagnoses")
