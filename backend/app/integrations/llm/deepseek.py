import asyncio
import json
import logging
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, Field, ValidationError

DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
THINKING_MODE = "disabled"
MAX_OUTPUT_TOKENS = 15000
logger = logging.getLogger("uvicorn.error.deepseek")


@dataclass(frozen=True)
class Completion:
    text: str | None
    input_tokens: int | None
    output_tokens: int | None
    finish_reason: str | None


class ProviderError(Exception):
    pass


class CompletionTokenDetails(BaseModel):
    reasoning_tokens: int | None = Field(default=None, ge=0)


class Usage(BaseModel):
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    prompt_cache_hit_tokens: int | None = Field(default=None, ge=0)
    prompt_cache_miss_tokens: int | None = Field(default=None, ge=0)
    completion_tokens_details: CompletionTokenDetails | None = None


class ToolFunction(BaseModel):
    name: str
    arguments: str


class ToolCall(BaseModel):
    type: str
    function: ToolFunction


class Message(BaseModel):
    content: str | None = None
    tool_calls: list[ToolCall] | None = None


class Choice(BaseModel):
    message: Message
    finish_reason: str | None = None


class ResponseBody(BaseModel):
    id: str | None = None
    model: str | None = None
    choices: list[Choice] = Field(min_length=1)
    usage: Usage | None = None


def complete(model: str, api_key: str, system: str, user: str) -> Completion:
    return asyncio.run(_complete(model, api_key, system, user))


async def _complete(
    model: str, api_key: str, system: str, user: str, *, response_schema: dict | None = None, function_name: str = "run_diagnosis",
) -> Completion:
    url = DEEPSEEK_URL
    format_params = {"response_format": {"type": "json_object"}}
    if response_schema is not None:
        url = "https://api.deepseek.com/beta/chat/completions"
        format_params = {
            "tools": [{"type": "function", "function": {
                "name": function_name, "strict": True, "parameters": response_schema,
            }}],
            "tool_choice": {"type": "function", "function": {"name": function_name}},
        }
    try:
        async with asyncio.timeout(90):
            async with httpx.AsyncClient(timeout=httpx.Timeout(85, connect=10)) as client:
                response = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": model,
                        "messages": [
                            {"role": "system", "content": system},
                            {"role": "user", "content": user},
                        ],
                        **format_params,
                        "thinking": {"type": THINKING_MODE},
                        "max_tokens": MAX_OUTPUT_TOKENS,
                        "stream": False,
                    },
                )
                response.raise_for_status()
                body = ResponseBody.model_validate_json(response.content)
    except httpx.HTTPStatusError as exc:
        raise ProviderError(f"DeepSeek 返回 HTTP {exc.response.status_code}。") from exc
    except (TimeoutError, httpx.TimeoutException) as exc:
        raise ProviderError("DeepSeek 请求超时，请稍后重试。") from exc
    except httpx.HTTPError as exc:
        raise ProviderError("无法连接 DeepSeek 服务。") from exc
    except ValidationError as exc:
        raise ProviderError("DeepSeek 返回了无法识别的响应。") from exc
    choice = body.choices[0]
    logger.info("deepseek_usage %s", json.dumps({
        "response_id": body.id,
        "requested_model": model,
        "response_model": body.model,
        "thinking": THINKING_MODE,
        "attempts": 1,
        "finish_reason": choice.finish_reason,
        "usage": body.usage.model_dump(exclude_none=True) if body.usage else None,
    }))
    output, finish = choice.message.content, choice.finish_reason
    if response_schema is not None:
        calls = choice.message.tool_calls or []
        if finish == "tool_calls" and len(calls) == 1:
            call = calls[0]
            if call.type == "function" and call.function.name == function_name:
                output, finish = call.function.arguments, "stop"
        else:
            output = None
        if finish == "stop" and output is None:
            finish = "missing_structured_output"
    # The provider's completion count already includes any reported reasoning tokens.
    return Completion(
        output,
        body.usage.prompt_tokens if body.usage else None,
        body.usage.completion_tokens if body.usage else None,
        finish,
    )



def strict_function_schema(schema: dict) -> dict:
    """Inline references and send only the strict function dialect's structural keywords."""
    keywords = {"type", "required", "additionalProperties", "items", "anyOf", "enum"}

    def convert(value):
        if isinstance(value, list):
            return [convert(item) for item in value]
        if not isinstance(value, dict):
            return value
        if "$ref" in value:
            return convert(schema["$defs"][value["$ref"].rsplit("/", 1)[1]])
        result = {key: convert(item) for key, item in value.items() if key in keywords}
        if "const" in value:
            result["enum"] = [value["const"]]
        if "properties" in value:
            result["properties"] = {name: convert(item) for name, item in value["properties"].items()}
        return result

    return convert(schema)


def complete_structured(
    model: str, api_key: str, system: str, user: str, *, schema: dict, function_name: str = "run_diagnosis",
) -> Completion:
    return asyncio.run(_complete(
        model, api_key, system, user, response_schema=strict_function_schema(schema), function_name=function_name,
    ))
