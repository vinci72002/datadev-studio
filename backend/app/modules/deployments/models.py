from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, DateTime, ForeignKey, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.projects.models import Base


class DeploymentPlan(Base):
    __tablename__ = "deployment_plans"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), index=True)
    plan: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    dolphinscheduler_submission: Mapped[dict | None] = mapped_column(JSON)
    bytebase_review: Mapped[dict | None] = mapped_column(JSON)
