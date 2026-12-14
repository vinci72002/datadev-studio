from alembic import context

from app.core.config import load_database_settings
from app.modules.code_generation.models import ProjectCode
from app.integrations.postgres import create_database_engine
from app.modules.deployments.diagnosis_models import AIDiagnosis
from app.modules.deployments.models import DeploymentPlan
from app.modules.deployments.run_models import WorkflowRun, TaskRun, TaskRunLog
from app.modules.platform_connections.models import PlatformConnection
from app.modules.solutions.models import ProjectSolution
from app.modules.sources.models import ProjectSources

engine = create_database_engine(load_database_settings())
try:
    if context.is_offline_mode():
        context.configure(dialect_name=engine.dialect.name, literal_binds=True, target_metadata=ProjectCode.metadata)
        with context.begin_transaction():
            context.run_migrations()
    else:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=ProjectCode.metadata)
            with context.begin_transaction():
                context.run_migrations()
finally:
    engine.dispose()
