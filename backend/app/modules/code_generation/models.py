from uuid import UUID

from sqlalchemy import CheckConstraint, JSON, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.projects.models import Base
from app.modules.requirements.models import AnalysisRun


class ProjectCode(AnalysisRun, Base):
    __tablename__ = "project_code"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="ck_project_code_status"),
    )

    revision: Mapped[UUID | None] = mapped_column(Uuid)
    edited: Mapped[bool] = mapped_column(default=False)
    design_assumptions: Mapped[list | None] = mapped_column(JSON)
    candidate: Mapped[dict | None] = mapped_column(JSON)
    generation_metadata: Mapped[dict | None] = mapped_column(JSON)
    confirmed_decisions: Mapped[list[str] | None] = mapped_column(JSON)
