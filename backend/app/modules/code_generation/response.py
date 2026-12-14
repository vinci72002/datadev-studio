import json

from app.services.ai_execution.json_response import load_json_response

from .schemas import DELIVERY_FILES, GeneratedCodeResult, ModelCodeResponse


def parse_code_response(text: str) -> GeneratedCodeResult:
    try:
        payload = load_json_response(text)
    except json.JSONDecodeError as error:
        raise invalid_json(error) from None
    files = payload.get("files") if isinstance(payload, dict) else None
    if isinstance(files, dict):
        response = ModelCodeResponse.model_validate(payload)
        payload = response.model_dump(by_alias=True)
        payload["files"] = [
            {"path": path, "language": "markdown" if path == "README.md" else "sql", **file}
            for path, file in payload["files"].items()
        ]
    elif isinstance(files, list) and len(files) != len(DELIVERY_FILES):
        raise ValueError(f"代码生成要求 files 包含四个文件，模型返回了 {len(files)} 个。")
    return GeneratedCodeResult.model_validate(payload)


def invalid_json(error: json.JSONDecodeError) -> ValueError:
    return ValueError(f"代码生成响应不是有效的 JSON（第 {error.lineno} 行，第 {error.colno} 列）。请重新生成。")
