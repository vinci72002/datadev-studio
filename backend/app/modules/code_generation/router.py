from io import BytesIO
from urllib.parse import quote
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, HTTPException, Query, Response

from app.core.config import load_code_generation_settings
from app.modules.projects.router import Database
from app.modules.requirements.repository import ProjectNotFound

from .schemas import CodeRead, CodeResult, FileUpdate, GenerateRequest
from .service import CodeConflict, CodeFileNotFound, generate_code, read_code, update_file

router = APIRouter(prefix="/projects/{project_id}/code", tags=["代码生成"])


@router.get("", response_model=CodeRead)
def get_code(project_id: UUID, db: Database) -> CodeRead:
    try:
        return read_code(db, project_id, load_code_generation_settings().configured)
    except ProjectNotFound as exc:
        raise HTTPException(404, "项目不存在或已删除。") from exc


@router.post("/generate", response_model=CodeRead)
def start_generation(project_id: UUID, body: GenerateRequest, db: Database) -> CodeRead:
    settings = load_code_generation_settings()
    if not settings.configured:
        raise HTTPException(503, "请先配置 DeepSeek API Key。")
    try:
        return generate_code(db, project_id, settings, body)
    except ProjectNotFound as exc:
        raise HTTPException(404, "项目不存在或已删除。") from exc
    except CodeConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.put("/file", response_model=CodeRead)
def save_file(project_id: UUID, body: FileUpdate, db: Database) -> CodeRead:
    try:
        return update_file(db, project_id, body, load_code_generation_settings().configured)
    except (ProjectNotFound, CodeFileNotFound) as exc:
        raise HTTPException(404, "项目或代码文件不存在。") from exc
    except CodeConflict as exc:
        raise HTTPException(409, str(exc)) from exc


def saved_delivery(db: Database, project_id: UUID) -> CodeResult:
    try:
        result = read_code(db, project_id, configured=False).result
    except ProjectNotFound as exc:
        raise HTTPException(404, "项目不存在或已删除。") from exc
    if result is None:
        raise HTTPException(404, "暂无已保存的项目代码。")
    db.rollback()
    return result


def attachment(content: bytes, name: str, media_type: str) -> Response:
    return Response(content=content, media_type=media_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    })


@router.get("/download/file")
def download_file(project_id: UUID, db: Database, path: str = Query(min_length=1, max_length=240)) -> Response:
    result = saved_delivery(db, project_id)
    file = next((file for file in result.files if file.path == path), None)
    if file is None:
        raise HTTPException(404, "代码文件不存在。")
    return attachment(file.content.encode("utf-8"), file.path.rsplit("/", 1)[-1], "application/octet-stream")


@router.get("/download/zip")
def download_zip(project_id: UUID, db: Database) -> Response:
    result = saved_delivery(db, project_id)
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for file in result.files:
            archive.writestr(file.path, file.content.encode("utf-8"))
    return attachment(buffer.getvalue(), f"{result.project_name}.zip", "application/zip")
