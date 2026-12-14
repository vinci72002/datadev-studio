from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.projects.models import Base


class AnalysisRun:
    project_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("projects.id"), primary_key=True)
    run_id: Mapped[UUID] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(16))
    model: Mapped[str] = mapped_column(String(255))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    result: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    result_fingerprint: Mapped[str | None] = mapped_column(String(64))
    result_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_model: Mapped[str | None] = mapped_column(String(255))


class Stage1Analysis(AnalysisRun, Base):
    __tablename__ = "stage_1_analyses"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="ck_stage_1_analyses_status"),
    )


class Stage2Analysis(AnalysisRun, Base):
    __tablename__ = "stage_2_analyses"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="ck_stage_2_analyses_status"),
    )

    stage_1_run_id: Mapped[UUID] = mapped_column(Uuid)


class Stage3Analysis(AnalysisRun, Base):
    __tablename__ = "stage_3_analyses"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="ck_stage_3_analyses_status"),
    )

    stage_1_run_id: Mapped[UUID] = mapped_column(Uuid)
    stage_2_run_id: Mapped[UUID] = mapped_column(Uuid)


class Stage4Analysis(AnalysisRun, Base):
    __tablename__ = "stage_4_analyses"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="ck_stage_4_analyses_status"),
    )
