"""Store current project sources."""

import sqlalchemy as sa
from alembic import op

revision = "0002_project_sources"
down_revision = "0001_create_projects"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_sources",
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), primary_key=True),
        sa.Column("document_text", sa.Text()),
        sa.Column("document_filename", sa.String(255)),
        sa.Column("document_updated_at", sa.DateTime(timezone=True)),
        sa.Column("ddl_text", sa.Text()),
        sa.Column("ddl_filename", sa.String(255)),
        sa.Column("ddl_dialect", sa.String(10)),
        sa.Column("ddl_tables", sa.JSON()),
        sa.Column("ddl_updated_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("project_sources")
