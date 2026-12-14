from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.projects.models import Project
from app.modules.projects.router import Database

from .ddl import parse_ddl
from .documents import extract_document
from .models import ProjectSources
from .schemas import (
    MAX_FILE_BYTES, DdlInput, DdlPreview, Dialect, DocumentRead,
    MetadataRead, SourcesRead, SourceText, TableMetadata,
)

router = APIRouter(prefix="/projects/{project_id}/sources", tags=["需求输入"])


def lock_project_sources(db: Session, project_id: UUID) -> ProjectSources:
    project = db.scalar(
        select(Project.id)
        .where(Project.id == project_id, Project.deleted_at.is_(None))
        .with_for_update()
    )
    if project is None:
        raise HTTPException(404, "项目不存在或已删除。")
    sources = db.get(ProjectSources, project_id)
    if sources is None:
        sources = ProjectSources(project_id=project_id)
        db.add(sources)
    return sources


def check_upload_project(db: Session, project_id: UUID) -> None:
    project = db.scalar(select(Project.id).where(Project.id == project_id, Project.deleted_at.is_(None)))
    if project is None:
        raise HTTPException(404, "项目不存在或已删除。")
    db.rollback()


def read_upload(file: UploadFile, allowed: set[str]) -> tuple[str, str, bytes]:
    filename = PurePosixPath((file.filename or "").replace("\\", "/")).name
    extension = PurePosixPath(filename).suffix.lower()
    if extension not in allowed or len(filename) > 255:
        raise HTTPException(415, "文件类型或文件名不符合要求。")
    data = file.file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, "单个文件不能超过 5 MiB。")
    return filename, extension, data


def ddl_tables(data: DdlInput) -> list[TableMetadata]:
    try:
        return parse_ddl(data.text, data.dialect)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("", response_model=SourcesRead)
def get_current_sources(project_id: UUID, db: Database) -> SourcesRead:
    row = db.execute(
        select(Project.id, ProjectSources)
        .outerjoin(ProjectSources, ProjectSources.project_id == Project.id)
        .where(Project.id == project_id, Project.deleted_at.is_(None))
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "项目不存在或已删除。")
    sources = row[1]
    result = SourcesRead()
    if sources is None:
        return result
    if sources.document_text is not None:
        result.document = DocumentRead(
            text=sources.document_text, filename=sources.document_filename,
            updated_at=sources.document_updated_at,
        )
    if sources.ddl_text is not None:
        result.metadata = MetadataRead(
            text=sources.ddl_text, filename=sources.ddl_filename,
            dialect=sources.ddl_dialect, tables=sources.ddl_tables,
            updated_at=sources.ddl_updated_at,
        )
    return result


@router.post("/document/import", response_model=SourceText)
def import_document(project_id: UUID, file: UploadFile, db: Database) -> SourceText:
    check_upload_project(db, project_id)
    filename, extension, data = read_upload(file, {".md", ".markdown", ".txt", ".pdf", ".docx"})
    try:
        return SourceText(text=extract_document(extension, data), filename=filename)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.put("/document", response_model=DocumentRead)
def save_document(project_id: UUID, body: SourceText, db: Database) -> DocumentRead:
    saved = DocumentRead(**body.model_dump(), updated_at=datetime.now(timezone.utc))
    with db.begin():
        sources = lock_project_sources(db, project_id)
        sources.document_text = saved.text
        sources.document_filename = saved.filename
        sources.document_updated_at = saved.updated_at
    return saved


@router.post("/metadata/parse", response_model=DdlPreview)
def preview_metadata(project_id: UUID, body: DdlInput, db: Database) -> DdlPreview:
    check_upload_project(db, project_id)
    return DdlPreview(**body.model_dump(), tables=ddl_tables(body))


@router.post("/metadata/import", response_model=DdlPreview)
def import_metadata(
    project_id: UUID, file: UploadFile, db: Database, dialect: Annotated[Dialect, Form()] = "postgres"
) -> DdlPreview:
    check_upload_project(db, project_id)
    filename, extension, data = read_upload(file, {".sql", ".ddl"})
    try:
        body = DdlInput(text=extract_document(extension, data), filename=filename, dialect=dialect)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return DdlPreview(**body.model_dump(), tables=ddl_tables(body))


@router.put("/metadata", response_model=MetadataRead)
def save_metadata(project_id: UUID, body: DdlInput, db: Database) -> MetadataRead:
    saved = MetadataRead(**body.model_dump(), tables=ddl_tables(body), updated_at=datetime.now(timezone.utc))
    with db.begin():
        sources = lock_project_sources(db, project_id)
        sources.ddl_text = saved.text
        sources.ddl_filename = saved.filename
        sources.ddl_dialect = saved.dialect
        sources.ddl_tables = [table.model_dump() for table in saved.tables]
        sources.ddl_updated_at = saved.updated_at
    return saved
