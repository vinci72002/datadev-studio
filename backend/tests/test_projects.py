from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.main import app
from app.modules.projects.models import Base, Project


@pytest.fixture
def projects_client(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    monkeypatch.setenv("DB_PASSWORD", "test-password")
    monkeypatch.setattr("app.main.create_database_engine", lambda settings: engine)
    with TestClient(app) as client:
        yield client, engine


def test_create_read_search_update_and_soft_delete(projects_client):
    client, engine = projects_client
    response = client.post("/api/projects", json={"name": "  订单报表  ", "description": "Revenue 100%"})
    assert response.status_code == 201
    created = response.json()
    assert created["name"] == "订单报表"
    assert created["status"] == "in_progress"
    url = f"/api/projects/{created['id']}"

    assert client.get(url).json() == created
    assert client.get("/api/projects", params={"q": "revenue"}).json() == [created]
    assert client.get("/api/projects", params={"q": "100%"}).json() == [created]
    assert client.get("/api/projects", params={"q": "_"}).json() == []

    values = {"name": "月度报表", "description": "月度指标", "status": "completed"}
    response = client.put(url, json=values)
    assert response.status_code == 200
    updated = response.json()
    assert {key: updated[key] for key in values} == values
    assert updated["id"] == created["id"]
    assert updated["created_at"] == created["created_at"]

    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    assert client.get("/api/projects").json() == []
    assert client.put(url, json=values).status_code == 404
    assert client.delete(url).status_code == 404
    with Session(engine) as db:
        project = db.query(Project).one()
        assert project.deleted_at is not None
        assert project.name == "月度报表"


@pytest.mark.parametrize("payload", [
    {"name": " "},
    {"name": "A" * 121},
    {"name": "日报", "description": "X" * 2001},
    {"name": "日报", "status": "unknown"},
])
def test_rejects_invalid_projects(projects_client, payload):
    client, _ = projects_client
    assert client.post("/api/projects", json=payload).status_code == 422
    assert client.get("/api/projects").json() == []


def test_archived_project_is_still_accessible(projects_client):
    client, _ = projects_client
    archived = client.post("/api/projects", json={"name": "历史项目", "status": "archived"}).json()
    assert client.get(f"/api/projects/{archived['id']}").json() == archived
    assert client.get("/api/projects").json() == [archived]
    assert client.get(f"/api/projects/{uuid4()}").status_code == 404


def test_delivery_metadata_defaults_and_survives_project_edits(projects_client):
    client, _ = projects_client
    project = client.post("/api/projects", json={"name": "项目交付"}).json()
    url = f"/api/projects/{project['id']}"
    assert project["document_version"] == "V1.0" and project["requirement_number"] is None
    assert client.put(url + "/delivery", json={"requirement_number": "REQ-12"}).status_code == 422
    delivery = client.put(url + "/delivery", json={
        "requirement_number": " REQ-12 ", "developer_name": " 张三 ", "reviewer_name": "",
    })
    assert delivery.status_code == 200
    assert delivery.json()["reviewer_name"] is None
    edited = client.put(url, json={"name": "新名称", "description": "", "status": "in_progress"}).json()
    assert edited["requirement_number"] == "REQ-12" and edited["developer_name"] == "张三"
    assert edited["document_version"] == "V1.0"
