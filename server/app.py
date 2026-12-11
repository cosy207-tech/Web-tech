"""Tạo ứng dụng ASGI: API, tệp tĩnh, tiêu đề bảo mật, tác vụ nền."""
import asyncio
import contextlib
import logging

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import clock, services
from .api import admin, auth, builder, orders, payments, shop, assistant  # noqa: F401  (đăng ký đường dẫn)
from .config import ROOT, Config
from .db import Database
from .web import build_routes

log = logging.getLogger("techshop")

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; object-src 'none'; "
       "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


class SecurityHeaders:
    def __init__(self, app, production: bool):
        self.app = app
        headers = {"content-security-policy": CSP, "x-content-type-options": "nosniff", "x-frame-options": "DENY",
                   "referrer-policy": "strict-origin-when-cross-origin",
                   "permissions-policy": "camera=(), microphone=(), geolocation=()"}
        if production:
            headers["strict-transport-security"] = "max-age=31536000"
        self.headers = [(k.encode(), v.encode()) for k, v in headers.items()]

    async def __call__(self, scope, receive, send):
        async def wrapped(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), *self.headers]
            await send(message)
        await self.app(scope, receive, wrapped if scope["type"] == "http" else send)


def housekeeping(db: Database) -> None:
    services.expire_orders(db)
    now = clock.now_ms()
    with db.tx() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at<?", (now,))
        conn.execute("DELETE FROM rate_limits WHERE ts<?", (now - clock.DAY,))
        conn.execute("DELETE FROM otps WHERE expires_at<? AND reset_expires<?", (now - clock.HOUR, now))
        conn.execute("DELETE FROM pending_registrations WHERE expires_at<?", (now,))
        conn.execute("DELETE FROM checkout_codes WHERE created_at<?", (now - 7 * clock.DAY,))


def create_app(cfg: Config | None = None) -> Starlette:
    cfg = cfg or Config()
    db = Database(cfg.db_path)
    db.init()
    (cfg.upload_dir / "products").mkdir(parents=True, exist_ok=True)
    (cfg.upload_dir / "returns").mkdir(parents=True, exist_ok=True)

    @contextlib.asynccontextmanager
    async def lifespan(app):
        for warning in cfg.warnings():
            log.warning(warning)

        async def loop():
            while True:
                try:
                    await run_in_threadpool(housekeeping, db)
                except Exception:
                    log.exception("Lỗi tác vụ nền")
                await asyncio.sleep(60)

        task = asyncio.create_task(loop())
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def api_not_found(request):
        return JSONResponse({"error": "Không tìm thấy."}, status_code=404)

    routes = build_routes() + [
        Route("/api/{rest:path}", api_not_found, methods=["GET", "POST", "PUT", "PATCH", "DELETE"]),
        # Chỉ ảnh sản phẩm được công khai; ảnh đổi trả đi qua API có kiểm tra quyền.
        Mount("/media/products", StaticFiles(directory=cfg.upload_dir / "products")),
        Mount("/", StaticFiles(directory=ROOT / "public", html=True)),
    ]
    app = Starlette(routes=routes, lifespan=lifespan, middleware=[Middleware(SecurityHeaders, production=cfg.production)])
    app.state.cfg = cfg
    app.state.db = db
    return app
