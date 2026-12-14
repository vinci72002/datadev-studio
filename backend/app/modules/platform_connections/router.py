import json
import os
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from cryptography.fernet import Fernet
from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator
from sqlalchemy import select

from app.integrations.platforms.bytebase import BytebaseError, bytebase_session, list_targets, test_bytebase
from app.integrations.platforms.dolphinscheduler import list_dolphinscheduler_targets, test_dolphinscheduler, workflow_resource
from app.integrations.platforms.registry import PLATFORMS
from app.modules.projects.router import Database

from .credentials import read_credentials
from .models import PlatformConnection

class ConnectionRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def validated(request: Request):
            try:
                return await handler(request)
            except RequestValidationError:
                raise HTTPException(422, "平台连接配置格式无效。") from None

        return validated


CONNECTION_TESTS = {"bytebase": test_bytebase, "dolphinscheduler": test_dolphinscheduler}


router = APIRouter(prefix="/platform-connections", tags=["平台连接"], route_class=ConnectionRoute)


class ConnectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    platform: str
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    environment: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    api_url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    auth: dict[str, SecretStr] | None = Field(default=None, max_length=5)

    @field_validator("api_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or (
            parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment
            or any(char.isspace() or ord(char) < 32 for char in value) or "\\" in value
        ):
            raise ValueError("请输入不含凭证、查询参数或片段的 HTTP(S) API 地址。")
        _ = parsed.port
        return value


def public_connection(connection: PlatformConnection) -> dict:
    return {
        "id": connection.id, "platform": connection.platform, "name": connection.name,
        "environment": connection.environment, "api_url": connection.api_url,
        "credential_configured": connection.credential is not None,
        "status": connection.test_status or ("untested" if connection.platform in CONNECTION_TESTS else "not_connected"),
    }


def get_connection(db: Database, connection_id: UUID) -> PlatformConnection:
    connection = db.get(PlatformConnection, connection_id)
    if connection is None:
        raise HTTPException(404, "平台连接不存在。")
    return connection


def apply_config(connection: PlatformConnection, body: ConnectionInput) -> None:
    platform = PLATFORMS.get(body.platform)
    if platform is None:
        raise HTTPException(422, "不支持的平台类型。")
    target_changed = (
        connection.platform != body.platform
        or (connection.api_url or "").rstrip("/") != body.api_url.rstrip("/")
    )
    if body.auth is not None:
        values = {key: value.get_secret_value().strip() for key, value in body.auth.items()}
        if values and (set(values) != {field["key"] for field in platform["auth_fields"]} or
                       any(not value or len(value) > 4096 for value in values.values())):
            raise HTTPException(422, "请完整填写该平台的认证参数。")
        if values:
            try:
                cipher = Fernet(os.environ.get("PLATFORM_CREDENTIAL_KEY", "").encode())
            except ValueError as exc:
                raise HTTPException(503, "平台凭证加密密钥尚未配置。") from exc
            connection.credential = cipher.encrypt(json.dumps(values).encode()).decode()
        else:
            connection.credential = None
    elif target_changed:
        connection.credential = None
    if target_changed or body.auth is not None:
        connection.test_status = None
    for key, value in body.model_dump(exclude={"auth"}).items():
        setattr(connection, key, value)


@router.get("/catalog")
def catalog() -> list[dict]:
    return [{"id": key, **platform, "api_ready": key in CONNECTION_TESTS} for key, platform in PLATFORMS.items()]


@router.get("")
def list_connections(db: Database) -> list[dict]:
    return [public_connection(item) for item in db.scalars(
        select(PlatformConnection).order_by(PlatformConnection.environment, PlatformConnection.name)
    )]


@router.post("", status_code=201)
def create_connection(body: ConnectionInput, db: Database) -> dict:
    with db.begin():
        item = PlatformConnection(id=uuid4())
        apply_config(item, body)
        db.add(item)
        return public_connection(item)


@router.put("/{connection_id}")
def update_connection(connection_id: UUID, body: ConnectionInput, db: Database) -> dict:
    with db.begin():
        item = get_connection(db, connection_id)
        apply_config(item, body)
        return public_connection(item)


@router.delete("/{connection_id}", status_code=204)
def delete_connection(connection_id: UUID, db: Database) -> Response:
    with db.begin():
        db.delete(get_connection(db, connection_id))
    return Response(status_code=204)


@router.post("/{connection_id}/test")
def test_connection(connection_id: UUID, db: Database) -> dict:
    connection = get_connection(db, connection_id)
    platform = connection.platform
    test_platform = CONNECTION_TESTS.get(platform)
    if test_platform is None:
        return {"status": "not_executed", "message": "尚未接入此平台的版本 API，未发起连接测试。"}
    api_url, credential = connection.api_url, connection.credential
    db.rollback()
    try:
        auth = read_credentials(credential, platform=platform)
    except ValueError as exc:
        status, message = "not_executed", str(exc)
    else:
        status, message = test_platform(api_url, **auth)
    with db.begin():
        current = db.get(PlatformConnection, connection_id, with_for_update=True)
        if current is None:
            raise HTTPException(404, "平台连接不存在。")
        if (current.platform, current.api_url, current.credential) != (platform, api_url, credential):
            raise HTTPException(409, "测试期间连接配置已修改，请重新测试。")
        current.test_status = status
    return {"status": status, "message": message}


@router.get("/{connection_id}/bytebase-targets")
def bytebase_targets(
    connection_id: UUID, db: Database,
    project: Annotated[str | None, Query(pattern=r"^projects/[A-Za-z0-9_-]{1,120}$")] = None,
) -> list[dict[str, str]]:
    connection = get_connection(db, connection_id)
    if connection.platform != "bytebase":
        raise HTTPException(422, "请选择 Bytebase 连接。")
    api_url, credential = connection.api_url, connection.credential
    db.rollback()
    try:
        auth = read_credentials(credential)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    try:
        with bytebase_session(api_url, **auth) as client:
            return list_targets(client, project)
    except BytebaseError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/{connection_id}/dolphinscheduler-targets")
def dolphinscheduler_targets(
    connection_id: UUID, db: Database, resource: Literal["projects", "datasources", "workflows"], project: str = "",
) -> list[dict[str, str]]:
    connection = get_connection(db, connection_id)
    if connection.platform != "dolphinscheduler":
        raise HTTPException(422, "请选择 DolphinScheduler 连接。")
    api_url, credential = connection.api_url, connection.credential
    db.rollback()
    try:
        auth = read_credentials(credential, platform="dolphinscheduler")
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    try:
        path = workflow_resource(project) if resource == "workflows" else resource
        return list_dolphinscheduler_targets(api_url, auth["token"], path)
    except ValueError as exc:
        raise HTTPException(502, str(exc)) from exc
