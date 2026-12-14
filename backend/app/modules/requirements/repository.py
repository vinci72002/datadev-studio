from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.projects.models import Project
from app.modules.sources.models import ProjectSources

from .models import AnalysisRun, Stage1Analysis, Stage2Analysis, Stage3Analysis, Stage4Analysis

Stage = Literal[1, 2, 3, 4]
STAGE_MODELS = (Stage1Analysis, Stage2Analysis, Stage3Analysis, Stage4Analysis)


class ProjectNotFound(Exception):
    pass


@dataclass(frozen=True)
class AnalysisSnapshot:
    sources: ProjectSources | None
    runs: tuple[AnalysisRun | None, ...]


def load_analysis(
    db: Session, project_id: UUID, stage: Stage, *, lock: bool = False
) -> AnalysisSnapshot:
    active_project = (Project.id == project_id) & Project.deleted_at.is_(None)
    models = STAGE_MODELS[:stage]
    if lock:
        # Source updates and stage transitions serialize on the same project row.
        if db.scalar(select(Project.id).where(active_project).with_for_update()) is None:
            raise ProjectNotFound
        return AnalysisSnapshot(
            db.get(ProjectSources, project_id),
            tuple(db.get(model, project_id) for model in models),
        )

    query = (
        select(ProjectSources, *models)
        .select_from(Project)
        .outerjoin(ProjectSources, ProjectSources.project_id == Project.id)
        .where(active_project)
    )
    for model in models:
        query = query.outerjoin(model, model.project_id == Project.id)
    row = db.execute(query).one_or_none()
    if row is None:
        raise ProjectNotFound
    return AnalysisSnapshot(row[0], tuple(row[1:]))
