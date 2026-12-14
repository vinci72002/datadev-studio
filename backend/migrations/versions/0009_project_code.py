"""Store code generation results and execution details."""

import sqlalchemy as sa
from alembic import op

revision = "0009_project_code"
down_revision = "0008_project_delivery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_code",
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), primary_key=True),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("model", sa.String(255), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("error", sa.Text()),
        sa.Column("result", sa.JSON()),
        sa.Column("result_fingerprint", sa.String(64)),
        sa.Column("result_at", sa.DateTime(timezone=True)),
        sa.Column("result_model", sa.String(255)),
        sa.Column("revision", sa.Uuid()),
        sa.Column("edited", sa.Boolean(), nullable=False),
        sa.Column("design_assumptions", sa.JSON()),
        sa.CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="ck_project_code_status"),
    )


def downgrade() -> None:
    op.drop_table("project_code")
