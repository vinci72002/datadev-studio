from uuid import UUID

from fastapi import APIRouter, HTTPException

from app.core.config import load_deepseek_settings
from app.modules.projects.router import Database

from .repository import ProjectNotFound, Stage, load_analysis
from .schemas import Stage1Read
from .service import AnalysisInProgress, AnalysisNotReady, PrerequisitesNotReady, StageRead, analysis_view, run_analysis
from .stage_2_schema import Stage2Read
from .stage_3_schema import Stage3Read
from .stage_4_schema import Stage4Read

router = APIRouter(prefix="/projects/{project_id}/requirements", tags=["AI 需求分析"])


def read_stage(project_id: UUID, db: Database, stage: Stage) -> StageRead:
    try:
        return analysis_view(load_analysis(db, project_id, stage), load_deepseek_settings().configured, stage)
    except ProjectNotFound as exc:
        raise HTTPException(404, "项目不存在或已删除。") from exc


def analyze_stage(project_id: UUID, db: Database, stage: Stage) -> StageRead:
    settings = load_deepseek_settings()
    if not settings.configured:
        raise HTTPException(503, "请先配置 DeepSeek API Key。")
    try:
        return run_analysis(db, project_id, settings, stage)
    except ProjectNotFound as exc:
        raise HTTPException(404, "项目不存在或已删除。") from exc
    except AnalysisNotReady as exc:
        raise HTTPException(422, "请先保存需求文档和数据库元数据。") from exc
    except PrerequisitesNotReady as exc:
        upstream = {2: "Stage 1", 3: "Stage 1 和 Stage 2", 4: "Stage 1、Stage 2 和 Stage 3"}[stage]
        raise HTTPException(409, f"请先完成有效的 {upstream} 分析。") from exc
    except AnalysisInProgress as exc:
        raise HTTPException(409, f"Stage {stage} 正在分析，请稍后查看。") from exc


@router.get("/stage-1", response_model=Stage1Read)
def get_stage_1(project_id: UUID, db: Database):
    return read_stage(project_id, db, 1)


@router.post("/stage-1", response_model=Stage1Read)
def analyze_stage_1(project_id: UUID, db: Database):
    return analyze_stage(project_id, db, 1)


@router.get("/stage-2", response_model=Stage2Read)
def get_stage_2(project_id: UUID, db: Database):
    return read_stage(project_id, db, 2)


@router.post("/stage-2", response_model=Stage2Read)
def analyze_stage_2(project_id: UUID, db: Database):
    return analyze_stage(project_id, db, 2)



@router.get("/stage-3", response_model=Stage3Read)
def get_stage_3(project_id: UUID, db: Database):
    return read_stage(project_id, db, 3)


@router.post("/stage-3", response_model=Stage3Read)
def analyze_stage_3(project_id: UUID, db: Database):
    return analyze_stage(project_id, db, 3)



@router.get("/stage-4", response_model=Stage4Read)
def get_stage_4(project_id: UUID, db: Database):
    return read_stage(project_id, db, 4)


@router.post("/stage-4", response_model=Stage4Read)
def analyze_stage_4(project_id: UUID, db: Database):
    return analyze_stage(project_id, db, 4)
