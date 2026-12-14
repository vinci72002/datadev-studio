import json
import re

SECRET = re.compile(
    r"password|passwd|pwd|secret|token|authorization|credential|api.?key|access.?key|private.?key|cookie|"
    r"connection.?string|database.?url|client.?key|密码|令牌|密钥", re.I,
)
SECRET_LINE = re.compile(
    r"(?:password|passwd|\bpwd\b|secret|token|authorization|credential|api.?key|access.?key|"
    r"private.?key|cookie|connection.?string|database.?url|client.?key|密码|令牌|密钥)"
    r"[\w.-]*[\x22\x27]?\s*[:=]|\b(?:Bearer|Basic)\s+[A-Za-z0-9+/=_-]{8,}|"
    r"(?:--password\s+|\s-p)[^\s]+|://[^\s/]+:[^\s/]+@|\beyJ[\w-]+\.[\w-]+\.[\w-]+",
    re.I,
)


def redact_line(line: str, secrets: tuple[str, ...], private_block: bool) -> tuple[str, bool]:
    if "-----BEGIN " in line:
        private_block = True
    if private_block:
        return "[已脱敏]", "-----END " not in line
    line = line.replace("\x00", "")
    if SECRET_LINE.search(line) or any(secret in line for secret in secrets):
        return "[已脱敏]", False
    return line, False


def secret_values(value) -> set[str]:
    if isinstance(value, list):
        return {secret for item in value for secret in secret_values(item)}
    if isinstance(value, dict):
        named_secret = any(isinstance(value.get(key), str) and SECRET.search(value[key])
                           for key in ("prop", "name", "key"))
        return {secret for key, item in value.items() for secret in (
            {item} if isinstance(item, str) and item and (
                SECRET.search(key) or (named_secret and key.casefold() in {"value", "defaultvalue"})
            ) else secret_values(item)
        )}
    if isinstance(value, str) and value.lstrip().startswith(("{", "[")):
        try:
            return secret_values(json.loads(value))
        except (ValueError, RecursionError):
            pass
    return set()


def redact_parameters(value, token: str):
    if isinstance(value, list):
        return [redact_parameters(item, token) for item in value]
    if isinstance(value, dict):
        sensitive_property = any(
            isinstance(value.get(key), str) and SECRET.search(value[key])
            for key in ("prop", "name", "key")
        )
        return {
            key: "[已脱敏]" if SECRET.search(key) or (sensitive_property and key.casefold() in {"value", "defaultvalue"})
            else redact_parameters(item, token)
            for key, item in value.items()
        }
    if isinstance(value, str):
        lines = value.split("\n")
        private_block = False
        result = []
        for line in lines:
            cleaned, private_block = redact_line(line, (token,), private_block)
            result.append(cleaned)
        return "\n".join(result)
    return value
