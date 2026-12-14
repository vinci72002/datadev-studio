import re
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response

from app.core.config import load_deepseek_settings
from app.modules.projects.router import Database
from app.modules.requirements.repository import ProjectNotFound
from app.modules.requirements.service import AnalysisInProgress, PrerequisitesNotReady

from app.services.solution_export.document import make_document
from app.services.solution_export.render import MEDIA_TYPES, ExportFormat, render_document

from .schemas import SolutionDocumentUpdate, SolutionParameters, SolutionRead
from .service import generate_solution, read_solution, write_document, write_parameters

router = APIRouter(prefix="/projects/{project_id}/solution", tags=["技术方案"])


@router.get("", response_model=SolutionRead)
def get_solution(project_id: UUID, db: Database) -> SolutionRead:
    try:
        return read_solution(db, project_id, load_deepseek_settings().configured)
    except ProjectNotFound as exc:
        raise HTTPException(404, "项目不存在或已删除。") from exc


@router.put("/parameters", response_model=SolutionRead)
def save_parameters(project_id: UUID, body: SolutionParameters, db: Database) -> SolutionRead:
    try:
        return write_parameters(db, project_id, body, load_deepseek_settings().configured)
    except ProjectNotFound as exc:
        raise HTTPException(404, "项目不存在或已删除。") from exc


@router.put("/document", response_model=SolutionRead)
def save_document(project_id: UUID, body: SolutionDocumentUpdate, db: Database) -> SolutionRead:
    try:
        return write_document(db, project_id, body, load_deepseek_settings().configured)
    except ProjectNotFound as exc:
        raise HTTPException(404, "项目不存在或已删除。") from exc


@router.post("/generate", response_model=SolutionRead)
def create_solution(project_id: UUID, db: Database, body: SolutionParameters | None = None) -> SolutionRead:
    settings = load_deepseek_settings()
    if not settings.configured:
        raise HTTPException(503, "请先配置 DeepSeek API Key。")
    try:
        return generate_solution(db, project_id, settings, body)
    except ProjectNotFound as exc:
        raise HTTPException(404, "项目不存在或已删除。") from exc
    except PrerequisitesNotReady as exc:
        raise HTTPException(409, "请先完成有效的四阶段需求分析。") from exc
    except AnalysisInProgress as exc:
        raise HTTPException(409, "技术方案正在生成，请稍后查看。") from exc



@router.get("/export/{format}")
def export_solution(project_id: UUID, format: ExportFormat, db: Database) -> Response:
    try:
        view = read_solution(db, project_id, configured=False)
    except ProjectNotFound as exc:
        raise HTTPException(404, "项目不存在或已删除。") from exc
    if view.result is None or view.result_at is None:
        raise HTTPException(404, "暂无已保存的技术方案。")
    db.rollback()
    document = make_document(view.document, view.result, legacy=view.legacy, stale=view.stale)
    safe_name = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", view.document.project_name)
    filename = quote(f"{safe_name}-技术方案.{format}", safe="")
    return Response(
        content=render_document(document, format),
        media_type=MEDIA_TYPES[format],
        headers={"Content-Disposition": f"attachment; filename=technical-solution.{format}; filename*=UTF-8''{filename}"},
    )
