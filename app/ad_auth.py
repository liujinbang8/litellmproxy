from datetime import datetime, timedelta, timezone

try:
    import jwt
except Exception:  # pragma: no cover - fallback for limited env
    jwt = None

try:
    from ldap3 import ALL, Connection, Server
    from ldap3.utils.conv import escape_filter_chars
except Exception:  # pragma: no cover - fallback for limited env
    ALL = Connection = Server = None

    def escape_filter_chars(value: str) -> str:
        return value

from app.config import settings


class ADAuthError(Exception):
    pass


def _normalize_username(username: str) -> list[str]:
    username = username.strip()
    if not username:
        return []

    candidates = {username}
    if "\\" in username:
        candidates.add(username.split("\\", 1)[1])
    if "@" in username:
        candidates.add(username.split("@", 1)[0])
    if "@" not in username:
        candidates.add(f"{username}@kingstar.com")
    return [item for item in candidates if item]


def _query_user_dn(host: str, port: int, username: str) -> tuple[str, dict[str, str]]:
    if Server is None or Connection is None:
        raise ADAuthError("ldap3 未安装，无法使用 AD 认证")

    server = Server(host=host, port=port, get_info=ALL)

    bind_identity = settings.ldap_bind_user or settings.ldap_bind_dn
    with Connection(
        server,
        user=bind_identity,
        password=settings.ldap_bind_password,
        auto_bind=True,
        raise_exceptions=True,
    ) as conn:
        username_candidates = _normalize_username(username)
        if not username_candidates:
            raise ADAuthError("用户名为空")

        filters = [
            f"(sAMAccountName={escape_filter_chars(candidate)})"
            for candidate in username_candidates
        ]
        filters.extend(
            f"(userPrincipalName={escape_filter_chars(candidate)})"
            for candidate in username_candidates
        )
        search_filter = f"(|{''.join(filters)})"
        conn.search(
            search_base=settings.ldap_base_dn,
            search_filter=search_filter,
            attributes=["distinguishedName", "sAMAccountName", "userPrincipalName", "mail", "displayName"],
            size_limit=1,
        )

        if not conn.entries:
            raise ADAuthError("未在 AD 中找到该用户")

        entry = conn.entries[0]
        user_info = {
            "username": str(entry.sAMAccountName.value or username),
            "upn": str(entry.userPrincipalName.value or ""),
            "mail": str(entry.mail.value or ""),
            "display_name": str(entry.displayName.value or ""),
            "auth_source": "ad",
        }
        return str(entry.entry_dn), user_info


def authenticate_ad_user(username: str, password: str) -> dict[str, str]:
    if not password:
        raise ADAuthError("密码为空")

    errors: list[str] = []
    for host, port in settings.parsed_ldap_servers():
        try:
            user_dn, user_info = _query_user_dn(host=host, port=port, username=username)

            user_server = Server(host=host, port=port, get_info=ALL)
            with Connection(
                user_server,
                user=user_dn,
                password=password,
                auto_bind=True,
                raise_exceptions=True,
            ):
                return user_info
        except Exception as exc:
            errors.append(f"{host}:{port} -> {exc}")

    raise ADAuthError("AD 认证失败: " + " | ".join(errors))


def issue_access_token(user_info: dict[str, str]) -> str:
    if jwt is None:
        raise ADAuthError("PyJWT 未安装，无法签发 token")

    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_info.get("username", "unknown"),
        "auth_provider": user_info.get("auth_provider", "unknown"),
        "upn": user_info.get("upn", ""),
        "mail": user_info.get("mail", ""),
        "display_name": user_info.get("display_name", ""),
        "auth_source": user_info.get("auth_source", "unknown"),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_exp_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    if jwt is None:
        raise ADAuthError("PyJWT 未安装，无法校验 token")
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
