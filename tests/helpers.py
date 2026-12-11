"""Chạy máy chủ thật (uvicorn) trong luồng riêng, có thể tua đồng hồ."""
import base64
import io
import shutil
import socket
import tempfile
import threading
import time
from datetime import datetime

import requests
import uvicorn
from PIL import Image

from manage import PC_SPECS_SEED, SEED, create_user, import_product_specs, import_products
from server import clock
from server.app import create_app
from server.config import Config

_real_now = clock.now_ms


class Server:
    def __init__(self, **env):
        self.dir = tempfile.mkdtemp(prefix="techshop-test-")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        base = dict(APP_ENV="development", DATA_DIR=self.dir, PORT=str(self.port), PUBLIC_URL=self.url,
                    BANK_NAME="Bank", BANK_ACCOUNT="111222333", BANK_HOLDER="SHOP", BANK_WEBHOOK_SECRET="hook-secret",
                    VNP_TMN_CODE="TESTCODE", VNP_HASH_SECRET="vnp-secret", RETURN_ADDRESS="1 Duong Kho, TP.HCM",
                    SMTP_HOST="smtp.invalid", SMTP_USER="shop@gmail.com", SMTP_PASSWORD="app-password",
                    SMTP_FROM="shop@gmail.com", SMS_API_URL="http://sms.invalid")
        base.update(env)
        self.cfg = Config(base)
        self.app = create_app(self.cfg)
        self.db = self.app.state.db
        import_products(self.db, SEED, update=False)
        import_product_specs(self.db, PC_SPECS_SEED)
        create_user(self.db, "admin", "admin-password-1", "admin")
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="error"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        for _ in range(200):
            if self.server.started:
                return
            time.sleep(0.02)
        raise RuntimeError("Máy chủ không khởi động")

    def stop(self):
        self.server.should_exit = True
        self.thread.join(5)
        clock.now_ms = _real_now
        shutil.rmtree(self.dir, ignore_errors=True)

    def one(self, sql, *args):
        with self.db.read() as c:
            return c.execute(sql, args).fetchone()[0]


def set_time(*parts):
    """Đặt đồng hồ hệ thống theo giờ Việt Nam; đồng hồ vẫn chạy tiếp từ mốc đó."""
    target = int(datetime(*parts, tzinfo=clock.VN).timestamp() * 1000)
    offset = target - _real_now()
    clock.now_ms = lambda: _real_now() + offset


def advance(ms):
    current = clock.now_ms
    clock.now_ms = lambda: current() + ms


class Client:
    def __init__(self, server):
        self.server = server
        self.url = server.url
        self.s = requests.Session()
        self.s.headers["X-TechShop"] = "1"

    def call(self, method, path, body=None, status=None, **kw):
        r = self.s.request(method, self.url + path, json=body, timeout=20, **kw)
        if status is None:
            assert r.status_code < 300, f"{method} {path} -> {r.status_code} {r.text}"
        else:
            assert r.status_code == status, f"{method} {path} -> {r.status_code} (cần {status}) {r.text}"
        return r.json()

    def get(self, path, status=None):
        return self.call("GET", path, None, status)

    def post(self, path, body=None, status=None):
        return self.call("POST", path, body or {}, status)

    def login(self, username, password):
        self.post("/api/auth/login", {"username": username, "password": password})
        return self

    def register(self, username, phone, password="secret1"):
        # Test helper tạo user trực tiếp để các bài kiểm thử nghiệp vụ không phụ thuộc hộp thư thật.
        from manage import create_user
        create_user(self.server.db, username, password, "customer", phone, f"{username}@gmail.com")
        return self.login(username, password)

    def add(self, product, qty=1, variant=0):
        for _ in range(qty):
            cart = self.post("/api/cart/add", {"productId": product, "variant": variant})
        return cart

    def order(self, method="cod", coupon="", status=None, **override):
        code = self.post("/api/checkout/start")["code"]
        quote = self.post("/api/checkout/quote", {"coupon": coupon})
        body = dict(code=code, name="Nguyễn An", phone="0911 222 333", address="12 Lê Lợi, Quận 1",
                    coupon=coupon, payMethod=method, bankConfirmed=True, expectedTotal=quote["total"])
        body.update(override)
        return self.post("/api/orders", body, status)


def image_url(color="red"):
    out = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()
