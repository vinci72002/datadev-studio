from uuid import UUID

from sqlalchemy import BigInteger, Boolean, ForeignKey, ForeignKeyConstraint, Integer, JSON, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.projects.models import Base


class WorkflowRun(Base):
    __tablename__ = "workflow_runs"

    plan_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("deployment_plans.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    details: Mapped[dict] = mapped_column(JSON)


class TaskRun(Base):
    __tablename__ = "task_runs"
    __table_args__ = (ForeignKeyConstraint(
        ["plan_id", "run_id"], ["workflow_runs.plan_id", "workflow_runs.id"], ondelete="CASCADE",
    ),)

    plan_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    run_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    details: Mapped[dict] = mapped_column(JSON)


class TaskRunLog(Base):
    __tablename__ = "task_run_logs"
    __table_args__ = (ForeignKeyConstraint(
        ["plan_id", "run_id", "task_id"], ["task_runs.plan_id", "task_runs.run_id", "task_runs.id"], ondelete="CASCADE",
    ),)

    plan_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    run_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    task_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    line_count: Mapped[int] = mapped_column(Integer)
    attempt: Mapped[str] = mapped_column(Text)
    complete: Mapped[bool] = mapped_column(Boolean)
    private_block: Mapped[bool] = mapped_column(Boolean)
