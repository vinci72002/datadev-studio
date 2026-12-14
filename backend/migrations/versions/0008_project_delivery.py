"""Store project delivery metadata for technical documents."""

import sqlalchemy as sa
from alembic import op

revision = "0008_project_delivery"
down_revision = "0007_project_solutions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("requirement_number", sa.String(80)))
    op.add_column("projects", sa.Column("requirement_version", sa.String(40)))
    op.add_column("projects", sa.Column("developer_name", sa.String(120)))
    op.add_column("projects", sa.Column("reviewer_name", sa.String(120)))
    op.add_column("projects", sa.Column("document_version", sa.String(40), nullable=False, server_default="V1.0"))


def downgrade() -> None:
    for name in ("document_version", "reviewer_name", "developer_name", "requirement_version", "requirement_number"):
        op.drop_column("projects", name)
