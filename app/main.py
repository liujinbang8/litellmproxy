from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.ad_auth import ADAuthError, authenticate_ad_user, decode_access_token, issue_access_token
from app.config import settings
from app.local_auth import LocalAuthError, authenticate_local_user

try:
    from litellm.proxy.proxy_server import app as litellm_proxy_app
except Exception:  # pragma: no cover - fallback for limited env
    litellm_proxy_app = FastAPI(title="LiteLLM Proxy (not available)")

    @litellm_proxy_app.get("/")
    def unavailable():
        return {"detail": "litellm proxy package is not available in current environment"}


class LoginRequest(BaseModel):
    username: str = Field(..., description="用户名")
    password: str = Field(..., description="密码")
    auth_channel: str = Field(default="auto", description="auto | local | ad")


app = FastAPI(title="LiteLLM Proxy + AD/Local Auth", version="1.1.0")
app.mount("/", litellm_proxy_app)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def _authenticate_by_channel(username: str, password: str, auth_channel: str) -> dict[str, str]:
    channel = (auth_channel or "auto").lower().strip()
    mode = settings.auth_mode_normalized()

    if channel == "local":
        if mode == "ad":
            raise HTTPException(status_code=400, detail="当前仅允许 AD 登录")
        try:
            return authenticate_local_user(username, password)
        except LocalAuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    if channel == "ad":
        if mode == "local":
            raise HTTPException(status_code=400, detail="当前仅允许本地登录")
        try:
            return authenticate_ad_user(username, password)
        except ADAuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    # auto mode: obey auth_mode
    if mode == "local":
        try:
            return authenticate_local_user(username, password)
        except LocalAuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    if mode == "ad":
        try:
            return authenticate_ad_user(username, password)
        except ADAuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    # both: prefer local first, fallback to AD
    try:
        return authenticate_local_user(username, password)
    except LocalAuthError:
        pass

    try:
        return authenticate_ad_user(username, password)
    except ADAuthError as exc:
        raise HTTPException(status_code=401, detail=f"本地和AD认证均失败: {exc}") from exc


@app.post("/auth/login")
def login(body: LoginRequest) -> dict[str, str | dict[str, str]]:
    user_info = _authenticate_by_channel(body.username, body.password, body.auth_channel)
    try:
        token = issue_access_token(user_info)
    except ADAuthError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user_info,
    }


@app.post("/auth/ad/login")
def ad_login(body: LoginRequest) -> dict[str, str | dict[str, str]]:
    body.auth_channel = "ad"
    return login(body)


@app.post("/auth/local/login")
def local_login(body: LoginRequest) -> dict[str, str | dict[str, str]]:
    body.auth_channel = "local"
    return login(body)


@app.middleware("http")
async def auth_guard(request: Request, call_next):
    path = request.url.path
    if path in settings.parsed_excluded_paths() or path.startswith("/auth/"):
        return await call_next(request)

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.lower().startswith("bearer "):
        return JSONResponse(status_code=401, content={"detail": "缺少 Bearer token"})

    token = auth_header.split(" ", 1)[1].strip()
    try:
        payload = decode_access_token(token)
        request.state.user = payload
    except Exception as exc:
        return JSONResponse(status_code=401, content={"detail": f"token 无效: {exc}"})

    return await call_next(request)
