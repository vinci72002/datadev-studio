from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, JSON, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.projects.models import Base
from app.modules.requirements.models import AnalysisRun


class ProjectSolution(AnalysisRun, Base):
    __tablename__ = "project_solutions"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="ck_project_solutions_status"),
    )

    parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    run_id: Mapped[UUID | None] = mapped_column(Uuid)
    status: Mapped[str | None] = mapped_column(String(16))
    model: Mapped[str | None] = mapped_column(String(255))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
