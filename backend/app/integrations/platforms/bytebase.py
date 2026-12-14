import base64
import os
from contextlib import contextmanager
from urllib.parse import urlsplit

import httpx


class BytebaseError(Exception):
    def __init__(self, message: str, *, uncertain: bool = False, status_code: int | None = None):
        super().__init__(message)
        self.uncertain = uncertain
        self.status_code = status_code


@contextmanager
def bytebase_session(api_url: str, account: str, secret: str):
    parsed = urlsplit(api_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    allowed = {item.strip().rstrip("/") for item in os.getenv(
        "BYTEBASE_TEST_ORIGINS", "http://host.docker.internal:8080",
    ).split(",")}
    if origin not in allowed:
        raise BytebaseError("此地址未列入后端 BYTEBASE_TEST_ORIGINS，未发送凭证。")
    with httpx.Client(base_url=api_url.rstrip("/") + "/", timeout=5, follow_redirects=False, trust_env=False) as client:
        payload = api_request(client, "POST", "auth/login", "登录",
                              json={"email": account, "password": secret, "web": False})
        token = payload.get("token")
        if not isinstance(token, str) or not token or not token.isascii() or any(char.isspace() for char in token):
            raise BytebaseError("Bytebase 登录响应缺少有效 Token，请检查服务账号和 API 地址。")
        client.headers["Authorization"] = f"Bearer {token}"
        yield client


def api_request(client: httpx.Client, method: str, path: str, action: str, **kwargs) -> dict:
    try:
        response = client.request(method, "v1/" + path, **kwargs)
    except httpx.HTTPError:
        raise BytebaseError(f"Bytebase {action}请求超时或连接失败。", uncertain=True) from None
    if not response.is_success:
        detail = "请检查服务账号权限和目标配置。" if response.status_code in (400, 401, 403, 404) else ""
        if action == "提交工单审核":
            try:
                error = response.json()
                message = error.get("message", "") if isinstance(error, dict) else ""
                message = message.lower() if isinstance(message, str) else ""
            except ValueError:
                message = ""
            for phrase, description in (
                ("plan checks are still running", "Bytebase 的 SQL 检查仍在运行，请检查结束后重试。"),
                ("plan checks have not run", "Bytebase 尚未开始 SQL 检查，请检查结束后重试。"),
                ("plan checks are stale", "Bytebase 的 SQL 检查已过期，请在工单中重新运行检查。"),
                ("plan checks did not pass", "Bytebase 的 SQL 检查未通过，请打开工单查看检查结果。"),
                ("require issue labels", "Bytebase 项目要求工单标签，请在 Bytebase 中补充后再提交。"),
                ("update_mask must be set", "Bytebase 未识别工单提交的更新字段。"),
            ):
                if phrase in message:
                    detail = description
                    break
        raise BytebaseError(f"Bytebase {action}返回 HTTP {response.status_code}。{detail}",
                            uncertain=response.status_code >= 500, status_code=response.status_code)
    try:
        data = response.json()
    except ValueError:
        raise BytebaseError(f"Bytebase {action}返回了无法识别的响应。", uncertain=True) from None
    if not isinstance(data, dict):
        raise BytebaseError(f"Bytebase {action}返回了无法识别的响应。", uncertain=True)
    return data


def test_bytebase(api_url: str, account: str, secret: str) -> tuple[str, str]:
    try:
        with bytebase_session(api_url, account, secret) as client:
            payload = api_request(client, "GET", "projects", "读取项目", params={"pageSize": 1})
            if not isinstance(payload.get("projects", []), list):
                return "failed", "Bytebase 返回了无法识别的项目响应。"
    except BytebaseError as exc:
        message = str(exc)
        if "读取项目返回 HTTP 403" in message:
            return "failed", "Bytebase 认证成功，但服务账号没有读取项目的权限。"
        return ("not_executed" if "未列入" in message else "failed"), message
    return "connected", "Bytebase 连接成功，已验证服务账号认证及项目读取。"


def upload_sheet(client: httpx.Client, project: str, sql: str) -> dict:
    return api_request(client, "POST", f"{project}/sheets", "保存 SQL",
                       json={"content": base64.b64encode(sql.encode()).decode()})


def find_plan(client: httpx.Client, project: str, title: str, marker: str | None = None) -> dict | None:
    token = ""
    matches = []
    while True:
        page = api_request(client, "GET", f"{project}/plans", "查询变更计划",
                           params={"pageSize": 100, **({"pageToken": token} if token else {})})
        matches.extend(
            plan for plan in page.get("plans", [])
            if (marker in (plan.get("description") or "").splitlines() if marker else plan.get("title") == title)
        )
        token = page.get("nextPageToken")
        if not token:
            break
    if len(matches) > 1:
        raise BytebaseError("Bytebase 中存在多个匹配计划，请在 Bytebase 核对后再处理。")
    return matches[0] if matches else None


def list_targets(client: httpx.Client, project: str | None = None) -> list[dict[str, str]]:
    path, key, action = (f"{project}/databases", "databases", "读取项目数据库") if project else (
        "projects", "projects", "读取项目",
    )
    token = ""
    options = {}
    while True:
        page = api_request(client, "GET", path, action, params={"pageSize": 100, **({"pageToken": token} if token else {})})
        for item in page.get(key, []):
            name = item.get("name", "")
            if not name.startswith(f"{project}/" if project else "projects/") or item.get("state") == "DELETED":
                continue
            if project:
                instance = (item.get("instanceResource") or {}).get("title")
                database = name.rsplit("/", 1)[-1]
                label = f"{instance} / {database}" if instance else database
            else:
                label = item.get("title") or name.removeprefix("projects/")
            options[name] = label
        token = page.get("nextPageToken")
        if not token:
            return [{"value": value, "label": label} for value, label in options.items()]
