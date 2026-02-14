import hmac
from hashlib import sha256

from app.config import settings


class LocalAuthError(Exception):
    pass


def _constant_time_eq(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def authenticate_local_user(username: str, password: str) -> dict[str, str]:
    if not settings.local_auth_enabled:
        raise LocalAuthError("本地账号登录未启用")
    if not username or not password:
        raise LocalAuthError("用户名或密码为空")

    users = settings.parsed_local_users()
    expected = users.get(username.strip())
    if expected is None:
        raise LocalAuthError("本地用户不存在")

    if expected.startswith("sha256$"):
        expected_hash = expected.split("$", 1)[1]
        provided_hash = sha256(password.encode("utf-8")).hexdigest()
        if not _constant_time_eq(provided_hash, expected_hash):
            raise LocalAuthError("本地用户认证失败")
    elif not _constant_time_eq(password, expected):
        raise LocalAuthError("本地用户认证失败")

    return {
        "username": username.strip(),
        "upn": "",
        "mail": "",
        "display_name": username.strip(),
        "auth_source": "local",
    }
