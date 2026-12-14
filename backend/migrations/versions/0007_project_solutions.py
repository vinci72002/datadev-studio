"""Store project technical parameters, current solution and execution details."""

import sqlalchemy as sa
from alembic import op

revision = "0007_project_solutions"
down_revision = "0006_stage_4_analysis"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_solutions",
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), primary_key=True),
        sa.Column("parameters", sa.JSON(), nullable=False),
        sa.Column("run_id", sa.Uuid()),
        sa.Column("status", sa.String(16)),
        sa.Column("model", sa.String(255)),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("error", sa.Text()),
        sa.Column("result", sa.JSON()),
        sa.Column("result_fingerprint", sa.String(64)),
        sa.Column("result_at", sa.DateTime(timezone=True)),
        sa.Column("result_model", sa.String(255)),
        sa.CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="ck_project_solutions_status"),
    )


def downgrade() -> None:
    op.drop_table("project_solutions")
