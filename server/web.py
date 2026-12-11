"""Lớp HTTP mỏng trên Starlette: định tuyến, xác thực, chống CSRF, giới hạn dung lượng."""
import json
import logging
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import security
from .errors import ApiError

log = logging.getLogger("techshop")
SESSION_COOKIE = "ts_session"
SMALL_BODY = 64 * 1024
LARGE_BODY = 4 * 1024 * 1024

ROUTES: list[dict] = []


def route(method: str, path: str, auth: str | None = "user", csrf: bool = True, max_body: int = SMALL_BODY):
    """auth: None (công khai), 'user' (đã đăng nhập), 'admin'."""
    def register(fn):
        ROUTES.append(dict(method=method, path=path, fn=fn, auth=auth, csrf=csrf, max_body=max_body))
        return fn
    return register


class Ctx:
    def __init__(self, app_state, request: Request, body: dict):
        self.cfg = app_state.cfg
        self.db = app_state.db
        self.params = request.path_params
        self.query = request.query_params
        self.headers = request.headers
        self.body = body
        self.ip = request.client.host if request.client else "?"
        self.token = request.cookies.get(SESSION_COOKIE, "")
        self.user = None
        self.new_token: str | None = None  # đặt cookie mới; "" nghĩa là xóa

    @property
    def is_admin(self) -> bool:
        return bool(self.user) and self.user["role"] == "admin"


def _check_csrf(request: Request, public_url: str) -> None:
    # Header tự đặt buộc trình duyệt phải preflight nếu gọi chéo trang (máy chủ không bật CORS).
    if request.headers.get("x-techshop") != "1":
        raise ApiError(403, "Yêu cầu bị từ chối.")
    origin = request.headers.get("origin")
    if origin:
        allowed = {urlsplit(public_url).netloc, request.headers.get("host", "")}
        if urlsplit(origin).netloc not in allowed:
            raise ApiError(403, "Yêu cầu bị từ chối.")


async def _read_body(request: Request, maximum: int) -> dict:
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > maximum:
            raise ApiError(413, "Dữ liệu gửi lên quá lớn.")
        chunks.append(chunk)
    raw = b"".join(chunks)
    if not raw:
        return {}
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        raise ApiError(400, "Dữ liệu gửi lên không hợp lệ.") from None
    if not isinstance(body, dict):
        raise ApiError(400, "Dữ liệu gửi lên không hợp lệ.")
    return body


def _execute(spec: dict, ctx: Ctx):
    with ctx.db.read() as conn:
        ctx.user = security.session_user(conn, ctx.token)
    if spec["auth"] and not ctx.user:
        raise ApiError(401, "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.")
    if spec["auth"] == "admin" and not ctx.is_admin:
        raise ApiError(403, "Chức năng chỉ dành cho quản trị viên.")
    return spec["fn"](ctx)


def _endpoint(spec: dict):
    async def endpoint(request: Request):
        state = request.app.state
        try:
            body = {}
            if request.method not in ("GET", "HEAD"):
                if spec["csrf"]:
                    _check_csrf(request, state.cfg.public_url)
                body = await _read_body(request, spec["max_body"])
            ctx = Ctx(state, request, body)
            result = await run_in_threadpool(_execute, spec, ctx)
            response = result if isinstance(result, Response) else JSONResponse(result if result is not None else {"ok": True})
            response.headers.setdefault("Cache-Control", "no-store")
            if ctx.new_token is not None:
                if ctx.new_token:
                    response.set_cookie(SESSION_COOKIE, ctx.new_token, max_age=state.cfg.session_days * 86400,
                                        httponly=True, secure=state.cfg.cookie_secure, samesite="lax", path="/")
                else:
                    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True,
                                           secure=state.cfg.cookie_secure, samesite="lax")
            return response
        except ApiError as err:
            return JSONResponse({"error": err.message, **err.extra}, status_code=err.status, headers={"Cache-Control": "no-store"})
        except Exception:
            log.exception("Lỗi xử lý %s %s", request.method, request.url.path)
            return JSONResponse({"error": "Hệ thống đang gặp lỗi. Vui lòng thử lại."}, status_code=500)
    return endpoint


def build_routes() -> list[Route]:
    by_path: dict[str, dict[str, dict]] = {}
    for spec in ROUTES:
        by_path.setdefault(spec["path"], {})[spec["method"]] = spec
    routes = []
    for path, methods in by_path.items():
        handlers = {m: _endpoint(s) for m, s in methods.items()}

        async def dispatch(request, handlers=handlers):
            method = "GET" if request.method == "HEAD" else request.method
            return await handlers[method](request)

        routes.append(Route(path, dispatch, methods=list(handlers)))
    return routes
