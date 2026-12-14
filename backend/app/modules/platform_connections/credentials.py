import json
import os

from cryptography.fernet import Fernet, InvalidToken


def read_credentials(credential: str | None, *, platform: str = "bytebase") -> dict[str, str]:
    if credential is None:
        raise ValueError("请先保存 DolphinScheduler 访问 Token。" if platform == "dolphinscheduler"
                         else "请先保存 Bytebase 服务账号邮箱和密钥。")
    try:
        cipher = Fernet(os.environ.get("PLATFORM_CREDENTIAL_KEY", "").encode())
        auth = json.loads(cipher.decrypt(credential.encode()))
        keys = ("token",) if platform == "dolphinscheduler" else ("account", "secret")
        return {key: auth[key] for key in keys}
    except (ValueError, InvalidToken, KeyError, TypeError):
        raise ValueError("无法解密已保存的凭证，请检查加密密钥或重新保存认证配置。") from None
