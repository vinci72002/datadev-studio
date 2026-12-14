import json
import re

JSON_FENCE = re.compile(r"\A```(?:json)?[ \t]*\r?\n(.*)\r?\n```\Z", re.IGNORECASE | re.DOTALL)
UNSUPPORTED_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("模型响应包含重复的 JSON 字段。")
        result[key] = value
    return result


def load_json_response(text: str):
    text = text.strip().removeprefix("\ufeff").strip()
    fence = JSON_FENCE.fullmatch(text)
    if fence:
        text = fence.group(1)
    try:
        return json.loads(text, object_pairs_hook=reject_duplicate_keys)
    except json.JSONDecodeError as error:
        # Preserve object and string boundaries when a model emits multiline code in a string.
        if not error.msg.startswith("Invalid control character") or UNSUPPORTED_CONTROLS.search(text):
            raise
        return json.loads(text, strict=False, object_pairs_hook=reject_duplicate_keys)
