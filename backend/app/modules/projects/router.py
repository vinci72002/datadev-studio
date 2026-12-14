from collections.abc import Iterator
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from .models import Project
from .schemas import ProjectCreate, ProjectDeliveryUpdate, ProjectRead, ProjectUpdate

router = APIRouter(prefix="/projects", tags=["项目"])


def project_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.database) as session:
        yield session


Database = Annotated[Session, Depends(project_session)]


def active_project(project_id: UUID):
    return (Project.id == project_id) & Project.deleted_at.is_(None)


def require_project(project: Project | None) -> Project:
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.get("", response_model=list[ProjectRead])
def list_projects(db: Database, q: Annotated[str, Query(max_length=120)] = "") -> list[ProjectRead]:
    query = select(Project).where(Project.deleted_at.is_(None))
    if term := q.strip():
        query = query.where(or_(
            Project.name.icontains(term, autoescape=True),
            Project.description.icontains(term, autoescape=True),
        ))
    query = query.order_by(Project.updated_at.desc(), Project.id)
    return [ProjectRead.model_validate(project) for project in db.scalars(query)]


@router.post("", response_model=ProjectRead, status_code=201)
def create_project(body: ProjectCreate, db: Database) -> ProjectRead:
    with db.begin():
        project = Project(id=uuid4(), **body.model_dump(mode="json"))
        db.add(project)
        db.flush()
        result = ProjectRead.model_validate(project)
    return result


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(project_id: UUID, db: Database) -> ProjectRead:
    project = db.scalar(select(Project).where(active_project(project_id)))
    return ProjectRead.model_validate(require_project(project))


@router.put("/{project_id}", response_model=ProjectRead)
def update_project(project_id: UUID, body: ProjectUpdate, db: Database) -> ProjectRead:
    with db.begin():
        project = db.scalar(
            update(Project)
            .where(active_project(project_id))
            .values(**body.model_dump(mode="json"), updated_at=func.now())
            .returning(Project)
        )
        result = ProjectRead.model_validate(require_project(project))
    return result


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: UUID, db: Database) -> Response:
    with db.begin():
        deleted_id = db.scalar(
            update(Project)
            .where(active_project(project_id))
            .values(deleted_at=func.now(), updated_at=func.now())
            .returning(Project.id)
        )
        if deleted_id is None:
            raise HTTPException(status_code=404, detail="Project not found")
    return Response(status_code=204)



@router.put("/{project_id}/delivery", response_model=ProjectRead)
def update_delivery(project_id: UUID, body: ProjectDeliveryUpdate, db: Database) -> ProjectRead:
    with db.begin():
        project = db.scalar(
            update(Project)
            .where(active_project(project_id))
            .values(**body.model_dump(), updated_at=func.now())
            .returning(Project)
        )
        result = ProjectRead.model_validate(require_project(project))
    return result
