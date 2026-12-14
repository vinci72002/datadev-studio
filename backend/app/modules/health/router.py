from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

router = APIRouter(tags=["健康检查"])


class HealthStatus(BaseModel):
    status: Literal["ok", "degraded"]
    database: Literal["reachable", "unreachable"]


@router.get(
    "/health",
    response_model=HealthStatus,
    responses={503: {"model": HealthStatus, "description": "数据库不可用"}},
)
def health(request: Request, response: Response) -> HealthStatus:
    engine: Engine = request.app.state.database
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        response.status_code = 503
        return HealthStatus(status="degraded", database="unreachable")

    return HealthStatus(status="ok", database="reachable")
