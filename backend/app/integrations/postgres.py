from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine

from app.core.config import DatabaseSettings


def create_database_engine(settings: DatabaseSettings) -> Engine:
    url = URL.create(
        "postgresql+psycopg",
        username=settings.user,
        password=settings.password.get_secret_value(),
        host=settings.host,
        port=settings.port,
        database=settings.name,
    )
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 2})
