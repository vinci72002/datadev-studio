from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.projects.models import Base


class ProjectSources(Base):
    __tablename__ = "project_sources"

    project_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("projects.id"), primary_key=True)
    document_text: Mapped[str | None] = mapped_column(Text)
    document_filename: Mapped[str | None] = mapped_column(String(255))
    document_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ddl_text: Mapped[str | None] = mapped_column(Text)
    ddl_filename: Mapped[str | None] = mapped_column(String(255))
    ddl_dialect: Mapped[str | None] = mapped_column(String(10))
    ddl_tables: Mapped[list[dict] | None] = mapped_column(JSON(none_as_null=True))
    ddl_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
