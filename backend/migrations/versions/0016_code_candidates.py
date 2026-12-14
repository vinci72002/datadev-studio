"""Store pending code packages and generation provenance."""

import sqlalchemy as sa
from alembic import op

revision = "0016_code_candidates"
down_revision = "0015_ai_diagnoses"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("project_code", sa.Column("candidate", sa.JSON(), nullable=True))
    op.add_column("project_code", sa.Column("generation_metadata", sa.JSON(), nullable=True))
    op.add_column("project_code", sa.Column("confirmed_decisions", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("project_code", "confirmed_decisions")
    op.drop_column("project_code", "generation_metadata")
    op.drop_column("project_code", "candidate")
