from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.main import app


@pytest.fixture
def health_client(monkeypatch):
    engine = MagicMock()
    monkeypatch.setenv("DB_PASSWORD", "test-password")
    monkeypatch.setattr("app.main.create_database_engine", lambda settings: engine)
    with TestClient(app) as client:
        yield client, engine
    engine.dispose.assert_called_once_with()


def test_health_checks_postgresql(health_client):
    client, engine = health_client

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "reachable"}
    connection = engine.connect.return_value.__enter__.return_value
    assert str(connection.execute.call_args.args[0]) == "SELECT 1"


def test_health_reports_db_failure_without_exposing_connection_details(health_client):
    client, engine = health_client
    engine.connect.side_effect = OperationalError(None, None, Exception("private error"))

    response = client.get("/api/health")

    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "unreachable"}
