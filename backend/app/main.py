from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import load_database_settings
from app.integrations.postgres import create_database_engine
from app.modules.code_generation.router import router as code_generation_router
from app.modules.deployments.diagnosis_router import router as diagnosis_router
from app.modules.deployments.router import router as deployments_router
from app.modules.deployments.run_router import router as run_logs_router
from app.modules.platform_connections.router import router as platform_connections_router
from app.modules.health.router import router as health_router
from app.modules.projects.router import router as projects_router
from app.modules.requirements.router import router as requirements_router
from app.modules.solutions.router import router as solutions_router
from app.modules.sources.router import router as sources_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = create_database_engine(load_database_settings())
    app.state.database = engine
    try:
        yield
    finally:
        engine.dispose()


app = FastAPI(title="DataDev Studio", lifespan=lifespan)
app.include_router(health_router, prefix="/api")
app.include_router(projects_router, prefix="/api")
app.include_router(sources_router, prefix="/api")
app.include_router(requirements_router, prefix="/api")
app.include_router(solutions_router, prefix="/api")
app.include_router(code_generation_router, prefix="/api")
app.include_router(deployments_router, prefix="/api")
app.include_router(run_logs_router, prefix="/api")
app.include_router(diagnosis_router, prefix="/api")
app.include_router(platform_connections_router, prefix="/api")
