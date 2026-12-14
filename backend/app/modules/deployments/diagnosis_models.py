from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, ForeignKeyConstraint, Index, Integer, JSON, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.projects.models import Base


class AIDiagnosis(Base):
    __tablename__ = "ai_diagnoses"
    __table_args__ = (
        ForeignKeyConstraint(["plan_id", "workflow_run_id", "task_run_id"],
                             ["task_runs.plan_id", "task_runs.run_id", "task_runs.id"], ondelete="CASCADE"),
        Index("ix_ai_diagnoses_task_history", "plan_id", "workflow_run_id", "task_run_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    plan_id: Mapped[UUID] = mapped_column(Uuid)
    workflow_run_id: Mapped[int] = mapped_column(BigInteger)
    task_run_id: Mapped[int] = mapped_column(BigInteger)
    log_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    model: Mapped[str] = mapped_column(String(255))
    result: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(String(500))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
