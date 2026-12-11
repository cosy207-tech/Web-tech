import shutil
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qsl, urlsplit

import pytest
import requests

from server import clock, pricing, vnpay
from server.config import Config, ConfigError

from .helpers import Client, Server, advance, image_url, set_time

DAY, HOUR, MIN = clock.DAY, clock.HOUR, clock.MINUTE


@pytest.fixture
def srv():
    set_time(2026, 11, 26, 10, 0)  # ngày thường
    s = Server()
    yield s
    s.stop()


@pytest.fixture
def admin(srv):
    return Client(srv).login("admin", "admin-password-1")


@pytest.fixture
def user(srv):
    return Client(srv).register("khach", "0901234567")


def stock(srv, pid):
    return srv.one("SELECT stock FROM products WHERE id=?", pid)


def deliver(admin, oid, start=0):
    for step in range(start, 4):
        order = admin.post(f"/api/orders/{oid}/advance", {"from": step})["order"]
    return order


# ---------- Quy tắc giá ----------
def test_sale_days_and_codes():
    from datetime import datetime
    d = lambda *a: datetime(*a, tzinfo=clock.VN)
    assert pricing.sale_label(d(2026, 11, 11, 0)) == "Sale ngày đôi 11/11"
    assert pricing.sale_label(d(2026, 1, 1, 0)) == "Sale ngày đôi 1/1 + Sale đầu tháng"
    assert pricing.sale_label(d(2026, 11, 15, 0)) == "Sale giữa tháng"
    assert pricing.sale_label(d(2026, 11, 26, 0)) is None
    assert pricing.code_problem("GIAM10", 100, d(2026, 11, 26, 9)) is None
    assert "ngày thường" in pricing.code_problem("GIAM10", 100, d(2026, 11, 15, 9))
    assert "ngày sale" in pricing.code_problem("SALE9H", 10**8, d(2026, 11, 26, 9))
    assert pricing.code_problem("SALE9H", 10**7, d(2026, 11, 15, 11, 59)) is None
    assert "hết hạn" in pricing.code_problem("SALE9H", 10**7, d(2026, 11, 15, 12))
    assert "Chưa đến" in pricing.code_problem("SALE12H", 10**7, d(2026, 11, 15, 11))
    assert "đủ điều kiện" in pricing.code_problem("GIAM500K", 9_999_999, d(2026, 11, 26, 9))
    assert pricing.discount("GIAM10", 50_000_000) == 2_000_000
    assert pricing.discount("GIAM10", 5_290_000) == 529_000
    assert pricing.discount("SALE9H", 10_000_000) == 800_000
    assert pricing.shipping_fee(4_999_999, 1) == 30_000 and pricing.shipping_fee(5_000_000, 1) == 0


def test_production_config_is_strict():
    good = dict(SECRET_KEY="x" * 40, PUBLIC_URL="https://shop.example", RETURN_ADDRESS="Kho A, đường B")
    assert not Config(good).demo
    for bad in (dict(good, SECRET_KEY=""), dict(good, PUBLIC_URL="http://shop.example"),
                dict(good, DEMO_MODE="1"), dict(good, COOKIE_SECURE="0"), dict(good, RETURN_ADDRESS="")):
        with pytest.raises(ConfigError):
            Config(bad)
    assert Config(good).otp_channels == [] and not Config(good).bank_enabled

def test_smtp_configuration_warning():
    partial = Config(dict(APP_ENV="development", SMTP_HOST="smtp.gmail.com"))
    assert "mail" in partial.otp_channels
    assert any("SMTP_USER" in warning for warning in partial.warnings())
    complete = Config(dict(APP_ENV="development", SMTP_HOST="smtp.gmail.com", SMTP_USER="shop@gmail.com",
                           SMTP_PASSWORD="app-password", SMTP_FROM="shop@gmail.com"))
    assert not any("SMTP_USER" in warning for warning in complete.warnings())


# ---------- Tài khoản ----------
def test_register_login_rules(srv, user):
    other = Client(srv)
    base = dict(username="moi", phone="0907777777", email="moi@gmail.com", password="abcdef", password2="abcdef")
    # API đăng ký cũ không còn được phép tạo tài khoản khi chưa xác thực OTP.
    other.post("/api/auth/register", base, status=400)
    for change in (dict(username="A b"), dict(phone="123"), dict(password="123", password2="123"),
                   dict(password2="khac12"), dict(username=["x"])):
        other.post("/api/auth/register/send", dict(base, **change), status=400)
    other.post("/api/auth/login", dict(username="khongco", password="x"), status=404)
    other.post("/api/auth/login", dict(username="khach", password="sai"), status=401)
    other.login("KHACH", "secret1")
    assert other.get("/api/me")["user"]["role"] == "customer"
    other.post("/api/auth/logout")
    assert other.get("/api/me")["user"] is None
    # Danh mục PC và chi tiết sản phẩm được xem công khai, không bắt buộc đăng nhập.
    public_products = other.get("/api/products")["products"]
    assert public_products and any(p["c"] == "PC" for p in public_products)
    assert other.get("/api/products/101/reviews")["reviews"] == []
    stored = srv.one("SELECT pw_hash FROM users WHERE username='khach'")
    assert stored.startswith("scrypt$") and "secret1" not in stored


def test_login_lockout_even_in_parallel(srv, user):
    def attempt(_):
        c = Client(srv)
        return c.s.post(srv.url + "/api/auth/login", json={"username": "khach", "password": "sai"}).status_code
    with ThreadPoolExecutor(20) as pool:
        codes = list(pool.map(attempt, range(30)))
    assert codes.count(401) == 10 and codes.count(429) == 20
    Client(srv).post("/api/auth/login", dict(username="khach", password="secret1"), status=429)
    advance(16 * MIN)
    Client(srv).login("khach", "secret1")


def test_csrf_and_permissions(srv, user, admin):
    r = requests.post(srv.url + "/api/cart/add", json={"productId": 105, "variant": 0}, cookies=user.s.cookies)
    assert r.status_code == 403
    r = user.s.post(srv.url + "/api/cart/add", json={"productId": 105, "variant": 0}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    user.call("PATCH", "/api/admin/products/105", {"price": 1}, status=403)
    user.get("/api/orders?scope=all", status=403)
    user.add(105)
    oid = user.order()["order"]["id"]
    stranger = Client(srv).register("laaa", "0908888888")
    stranger.get(f"/api/orders/{oid}", status=404)
    stranger.post(f"/api/orders/{oid}/cancel", status=404)
    user.post(f"/api/orders/{oid}/advance", {"from": 0}, status=403)
    # Quản trị không được hủy hay đánh giá thay khách
    admin.post(f"/api/orders/{oid}/cancel", status=404)
    assert requests.get(srv.url + "/media/returns/x.jpg").status_code == 404
    assert requests.get(srv.url + "/..%2fserver%2fconfig.py").status_code == 404
    h = requests.get(srv.url + "/").headers
    assert "script-src 'self'" in h["content-security-policy"] and h["x-frame-options"] == "DENY"
    user.call("POST", "/api/cart/add", {"x": "a" * 100_000}, status=413)
    assert user.s.post(srv.url + "/api/cart/add", data="[1]").status_code == 400


def test_profile_and_password(srv, user):
    Client(srv).register("b_user", "0902222222")
    p = dict(fullName="Trần Bình", phone="0901234567", email="khach@gmail.com", address="5 Hai Bà Trưng")
    for change, code in [(dict(fullName="a"), 400), (dict(phone=""), 400), (dict(phone="0902222222"), 409),
                         (dict(email="b_user@gmail.com"), 409), (dict(email="x"), 400)]:
        user.call("PUT", "/api/me/profile", dict(p, **change), status=code)
    assert user.call("PUT", "/api/me/profile", p)["user"]["fullName"] == "Trần Bình"
    second = Client(srv).login("khach", "secret1")
    pw = dict(oldPassword="secret1", password="secret2", password2="secret2")
    for change in (dict(oldPassword="x"), dict(password="1", password2="1"),
                   dict(password="secret1", password2="secret1"), dict(password2="zzzzzz")):
        user.post("/api/me/password", dict(pw, **change), status=400)
    user.post("/api/me/password", pw)
    assert second.get("/api/me")["user"] is None  # phiên khác bị đăng xuất
    assert user.get("/api/me")["user"]


def test_otp_reset(srv, user, monkeypatch):
    sent = []
    from server import notify
    monkeypatch.setattr(notify, "deliver_otp", lambda cfg, ch, dest, code: sent.append((ch, dest, code)))
    c = Client(srv)
    target = dict(channel="phone", contact="0901 234 567")
    out = c.post("/api/auth/forgot/send", target)
    assert "demoOtp" not in out and out["masked"] == "******567" and sent[0][1] == "0901234567"
    c.post("/api/auth/forgot/send", target, status=429)
    ghost = c.post("/api/auth/forgot/send", dict(channel="phone", contact="0999999999"))
    assert set(ghost) == set(out) and len(sent) == 1
    code = sent[0][2]
    wrong = "000000" if code != "000000" else "111111"
    for left in (4, 3, 2, 1):
        assert str(left) in c.post("/api/auth/forgot/verify", dict(target, code=wrong), status=400)["error"]
    c.post("/api/auth/forgot/verify", dict(target, code=wrong), status=400)
    c.post("/api/auth/forgot/verify", dict(target, code=code), status=400)  # đã khóa
    advance(31_000)
    c.post("/api/auth/forgot/send", target)
    code = sent[-1][2]
    token = c.post("/api/auth/forgot/verify", dict(target, code=code))["resetToken"]
    c.post("/api/auth/forgot/verify", dict(target, code=code), status=400)  # dùng một lần
    reset = dict(target, resetToken=token, password="matkhaumoi", password2="matkhaumoi")
    c.post("/api/auth/forgot/reset", dict(reset, resetToken="bia"), status=400)
    c.post("/api/auth/forgot/reset", dict(reset, contact="0999999999"), status=400)
    assert c.post("/api/auth/forgot/reset", reset)["username"] == "khach"
    c.post("/api/auth/forgot/reset", reset, status=400)
    assert user.get("/api/me")["user"] is None
    Client(srv).login("khach", "matkhaumoi")
    advance(31_000)
    c.post("/api/auth/forgot/send", dict(channel="mail", contact="khach@gmail.com"))
    code = sent[-1][2]
    advance(6 * MIN)
    c.post("/api/auth/forgot/verify", dict(channel="mail", contact="khach@gmail.com", code=code), status=400)


# ---------- Giỏ hàng, đặt hàng ----------
def test_cart_stock_gifts_shipping(srv, user):
    cart = user.add(105)
    assert cart["subtotal"] == 5_290_000 and cart["shipping"] == 0
    user.post("/api/cart/qty", {"key": "105:0", "delta": -1})
    cart = user.add(121)
    assert cart["shipping"] == 30_000
    user.post("/api/cart/qty", {"key": "121:0", "delta": -1})
    cart = user.add(102, 6)  # tồn 6; tai nghe tồn 12
    assert cart["gifts"] == [{"productId": 122, "name": "Tai nghe gaming HyperX Cloud Stinger (quà tặng)", "qty": 6}]
    user.post("/api/cart/add", {"productId": 102, "variant": 0}, status=409)
    user.post("/api/cart/qty", {"key": "102:0", "delta": 1}, status=409)
    user.add(101, 6)  # có phiên bản: tồn kho dùng chung
    user.add(101, 4, variant=1)
    user.post("/api/cart/add", {"productId": 101, "variant": 0}, status=409)
    user.post("/api/cart/add", {"productId": 101, "variant": 7}, status=400)
    cart = user.get("/api/cart")
    assert cart["gifts"][0]["qty"] == 12 and cart["giftShort"] == [{"short": "tai nghe", "got": 12, "want": 16}]
    assert next(x for x in cart["lines"] if x["key"] == "101:1")["price"] == 24_890_000
    cart = user.post("/api/cart/select", {"all": True, "selected": False})
    assert cart["subtotal"] == 0 and cart["shipping"] == 0 and not cart["gifts"]
    user.post("/api/checkout/start", status=400)
    cart = user.post("/api/cart/add", {"productId": 118, "variant": 0, "buyNow": True})
    assert cart["selectedCount"] == 1 and cart["gifts"][0]["productId"] == 121  # màn hình gaming tặng chuột


def test_order_totals_stock_and_idempotency(srv, user):
    user.add(101, 1, variant=1)
    user.add(105)
    user.post("/api/cart/select", {"key": "105:0", "selected": False})
    res = user.order(coupon="giam10")
    o = res["order"]
    assert (o["subtotal"], o["discount"], o["ship"], o["total"]) == (24_890_000, 2_000_000, 0, 22_890_000)
    assert [(i["q"], i["price"], i["gift"]) for i in o["items"]] == [(1, 24_890_000, False), (1, 0, True)]
    assert stock(srv, 101) == 9 and stock(srv, 122) == 11 and o["st"] == 0 and o["tab"] == "ship"
    assert o["eta"][1] - o["createdAt"] == 4 * DAY
    assert [x["key"] for x in user.get("/api/cart")["lines"]] == ["105:0"]  # món chưa chọn còn lại
    me = user.get("/api/me")["user"]
    assert me["fullName"] == "Nguyễn An" and me["address"] and me["phone"] == "0901234567"
    again = user.post("/api/orders", dict(code=o["id"], name="Nguyễn An", phone="0911222333", address="12 Lê Lợi, Quận 1",
                                          payMethod="cod", expectedTotal=1, coupon=""), status=200)
    assert again["order"]["id"] == o["id"] and srv.one("SELECT COUNT(*) FROM orders") == 1 and stock(srv, 101) == 9


def test_order_rejections(srv, user, admin):
    user.add(105)
    for change, code in [(dict(name=""), 400), (dict(address="ngan"), 400), (dict(phone="12345"), 400),
                         (dict(payMethod="tien"), 400), (dict(expectedTotal=1), 409), (dict(code="DH00000000"), 409)]:
        user.order(status=code, **change)
    user.order("bank", status=400, bankConfirmed=False)
    assert user.order(coupon="SALE9H", status=409)["couponRemoved"]
    admin.call("PATCH", "/api/admin/products/105", {"stock": 0})
    assert "không đủ hàng" in user.order(status=409)["error"]
    assert srv.one("SELECT COUNT(*) FROM orders") == 0 and stock(srv, 105) == 0


def test_sale_code_expires_between_quote_and_buy(srv, user):
    set_time(2026, 12, 15, 11, 59, 50)
    user.login("khach", "secret1")
    user.add(105)
    code = user.post("/api/checkout/start")["code"]
    q = user.post("/api/checkout/quote", {"coupon": "SALE9H"})
    assert q["couponError"]  # chưa đủ 10 triệu
    user.add(105)
    q = user.post("/api/checkout/quote", {"coupon": "SALE9H"})
    assert q["discount"] == 800_000
    assert [c["code"] for c in user.get("/api/coupons")["codes"]] == ["SALE9H"]
    advance(20_000)
    r = user.post("/api/orders", dict(code=code, name="A B", phone="0911222333", address="12 Lê Lợi, Quận 1",
                                      payMethod="cod", coupon="SALE9H", expectedTotal=q["total"]), status=409)
    assert r["couponRemoved"] and stock(srv, 105) == 25


def test_no_overselling_under_concurrency(srv, admin):
    admin.call("PATCH", "/api/admin/products/105", {"stock": 3})
    buyers = []
    for i in range(10):
        c = Client(srv).register(f"mua{i}", f"09300000{i:02d}")
        c.add(105)
        code = c.post("/api/checkout/start")["code"]
        buyers.append((c, code))

    def buy(item):
        c, code = item
        return c.s.post(srv.url + "/api/orders", json=dict(
            code=code, name="A B", phone="0911222333", address="12 Lê Lợi, Quận 1", payMethod="cod",
            coupon="", expectedTotal=5_290_000)).status_code
    with ThreadPoolExecutor(10) as pool:
        codes = list(pool.map(buy, buyers))
    assert sorted(codes) == [201] * 3 + [409] * 7 and stock(srv, 105) == 0


# ---------- Vòng đời đơn ----------
def test_fulfilment_cancel_edit(srv, user, admin):
    user.add(105, 2)
    oid = user.order()["order"]["id"]
    edit = dict(name="Lê Chi", phone="0912345678", address="99 Nguyễn Huệ, Quận 1")
    assert user.post(f"/api/orders/{oid}/delivery", edit)["order"]["edits"]["count"] == 1
    assert user.post(f"/api/orders/{oid}/delivery", edit)["order"]["edits"]["count"] == 1
    user.post(f"/api/orders/{oid}/delivery", dict(edit, phone="1"), status=400)
    admin.post(f"/api/orders/{oid}/advance", {"from": 0})
    admin.post(f"/api/orders/{oid}/advance", {"from": 0}, status=409)  # bấm đúp không nhảy bước
    admin.post(f"/api/orders/{oid}/advance", {"from": 1})
    user.post(f"/api/orders/{oid}/cancel", status=409)
    o = admin.post(f"/api/orders/{oid}/advance", {"from": 2})["order"]
    assert o["st"] == 3 and not o["canEdit"] and o["tab"] == "recv"
    user.post(f"/api/orders/{oid}/delivery", edit, status=409)
    o = admin.post(f"/api/orders/{oid}/advance", {"from": 3})["order"]
    assert o["st"] == 4 and o["paid"] and o["tab"] == "rev"
    admin.post(f"/api/orders/{oid}/advance", {"from": 4}, status=400)

    user.add(106, 2)
    oid2 = user.order()["order"]["id"]
    assert stock(srv, 106) == 10
    o = user.post(f"/api/orders/{oid2}/cancel")["order"]
    assert o["cx"] and o["refund"] == "none" and stock(srv, 106) == 12
    user.post(f"/api/orders/{oid2}/cancel", status=409)
    assert stock(srv, 106) == 12
    admin.post(f"/api/orders/{oid2}/advance", {"from": 0}, status=409)
    assert len(admin.get("/api/orders?scope=all")["orders"]) == 2


def test_review_only_after_delivery(srv, user, admin):
    user.add(105)
    user.add(101)
    oid = user.order()["order"]["id"]
    review = {"rating": 4, "text": "Hàng tốt lắm"}
    user.post(f"/api/orders/{oid}/review", review, status=409)
    deliver(admin, oid)
    user.post(f"/api/orders/{oid}/review", dict(review, text="ok"), status=400)
    user.post(f"/api/orders/{oid}/review", dict(review, rating=6), status=400)
    assert user.post(f"/api/orders/{oid}/review", review)["order"]["tab"] == ""
    user.post(f"/api/orders/{oid}/review", review, status=409)
    prods = {p["id"]: p for p in user.get("/api/products")["products"]}
    assert prods[105]["r"] == 4 and prods[105]["rc"] == 1 and prods[105]["sd"] == 1
    assert prods[122]["rc"] == 0 and prods[122]["sd"] == 0  # quà tặng không tính
    assert user.get("/api/products/105/reviews")["reviews"][0]["user"] == "khach"


def test_bank_transfer_confirm_and_expiry(srv, user, admin):
    user.add(105)
    o = user.order("bank")["order"]
    assert o["waitPay"] and o["tab"] == "pay"
    admin.post(f"/api/orders/{o['id']}/advance", {"from": 0}, status=409)
    user.post(f"/api/orders/{o['id']}/confirm-payment", status=403)
    user.post(f"/api/demo/orders/{o['id']}/pay", status=404)  # chế độ thử đang tắt
    o = admin.post(f"/api/orders/{o['id']}/confirm-payment")["order"]
    assert o["paid"] and o["st"] == 1
    o = user.post(f"/api/orders/{o['id']}/cancel")["order"]
    assert o["refund"] == "due"
    assert admin.post(f"/api/orders/{o['id']}/refunded")["order"]["refund"] == "done"
    admin.post(f"/api/orders/{o['id']}/refunded", status=409)

    user.add(106)
    oid = user.order("bank")["order"]["id"]
    assert stock(srv, 106) == 11
    advance(DAY - MIN)
    assert not user.get(f"/api/orders/{oid}")["order"]["cx"]
    advance(2 * MIN)
    o = user.get(f"/api/orders/{oid}")["order"]
    assert o["cx"] and o["cancelReason"] == "expired" and stock(srv, 106) == 12
    admin.post(f"/api/orders/{oid}/confirm-payment", status=409)


def test_bank_webhook(srv, user, admin):
    user.add(105)
    o = user.order("bank")["order"]
    hook = requests.Session()
    url = srv.url + "/api/webhooks/bank"
    auth = {"Authorization": "Bearer hook-secret"}
    body = {"transactionId": "T1", "amount": o["total"] - 1, "content": f"CK {o['id'].lower()} cam on"}
    assert hook.post(url, json=body).status_code == 401
    assert hook.post(url, json=body, headers=auth).json()["result"] == "amount_mismatch"
    body.update(transactionId="T2", amount=o["total"])
    assert hook.post(url, json=body, headers=auth).json()["result"] == "paid"
    assert hook.post(url, json=body, headers=auth).json()["repeated"]
    body["transactionId"] = "T3"
    assert hook.post(url, json=body, headers=auth).json()["result"] == "duplicate"
    got = admin.get(f"/api/orders/{o['id']}")["order"]
    assert got["paid"] and len(got["payments"]) == 3
    assert "payments" not in user.get(f"/api/orders/{o['id']}")["order"]

    user.add(106)
    late = user.order("bank")["order"]
    advance(DAY + MIN)
    body = {"transactionId": "T4", "amount": late["total"], "content": late["id"]}
    assert hook.post(url, json=body, headers=auth).json()["result"] == "refund_due"
    assert stock(srv, 106) == 12


def ipn(srv, pay_url, code="00", **change):
    sent = dict(parse_qsl(urlsplit(pay_url).query))
    data = {"vnp_TmnCode": "TESTCODE", "vnp_Amount": sent["vnp_Amount"], "vnp_TxnRef": sent["vnp_TxnRef"],
            "vnp_ResponseCode": code, "vnp_TransactionStatus": "00" if code == "00" else "02",
            "vnp_OrderInfo": sent["vnp_OrderInfo"], "vnp_TransactionNo": "1"}
    data.update(change)
    data["vnp_SecureHash"] = vnpay.sign("vnp-secret", data)
    return data, requests.get(srv.url + "/api/payments/vnpay/ipn", params=data).json()["RspCode"]


def test_vnpay(srv, user, admin):
    user.add(105)
    res = user.order("card")
    o, url = res["order"], res["payUrl"]
    q = dict(parse_qsl(urlsplit(url).query))
    assert q["vnp_Amount"] == str(o["total"] * 100) and vnpay.verify("vnp-secret", q) and not o["paid"]
    assert not vnpay.verify("vnp-secret", dict(q, vnp_Amount="100"))
    admin.post(f"/api/orders/{o['id']}/advance", {"from": 0}, status=409)
    admin.post(f"/api/orders/{o['id']}/confirm-payment", status=409)
    bad, _ = {}, None
    data, rsp = ipn(srv, url, "24")
    assert rsp == "00" and not user.get(f"/api/orders/{o['id']}")["order"]["paid"]
    assert ipn(srv, url, "24")[1] == "02"
    retry = user.post(f"/api/orders/{o['id']}/pay")["payUrl"]
    assert ipn(srv, retry, vnp_Amount="100")[1] == "04"
    assert ipn(srv, retry, vnp_TxnRef="DH00000000T1")[1] == "01"
    forged = dict(data, vnp_ResponseCode="00", vnp_TransactionStatus="00")
    assert requests.get(srv.url + "/api/payments/vnpay/ipn", params=forged).json()["RspCode"] == "97"
    data, rsp = ipn(srv, retry)
    assert rsp == "00" and ipn(srv, retry)[1] == "02"
    got = user.get(f"/api/orders/{o['id']}")["order"]
    assert got["paid"] and got["st"] == 1
    r = requests.get(srv.url + "/api/payments/vnpay/return", params=data, allow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/?pay=ok&order={o['id']}"
    r = requests.get(srv.url + "/api/payments/vnpay/return", params={"vnp_TxnRef": "x"}, allow_redirects=False)
    assert r.headers["location"] == "/?pay=invalid"

    user.add(106)
    res = user.order("card")
    advance(31 * MIN)
    late = user.get(f"/api/orders/{res['order']['id']}")["order"]
    assert late["cx"] and stock(srv, 106) == 12
    user.post(f"/api/orders/{late['id']}/pay", status=409)
    assert ipn(srv, res["payUrl"])[1] == "00"
    assert user.get(f"/api/orders/{late['id']}")["order"]["refund"] == "due"


# ---------- Đổi trả ----------
RETURN = dict(reason="Sản phẩm bị lỗi", note="Máy không lên nguồn khi bật", account="VCB 0123456789 NGUYEN AN")


def delivered_order(user, admin, product=102):
    user.add(product)
    oid = user.order()["order"]["id"]
    deliver(admin, oid)
    return oid


def test_return_flow(srv, user, admin):
    oid = delivered_order(user, admin)
    assert (stock(srv, 102), stock(srv, 122)) == (5, 11)
    path = f"/api/orders/{oid}/return"
    good = dict(RETURN, images=[image_url()])
    for change in (dict(note="ngắn"), dict(images=[]), dict(account="1"), dict(reason="x"),
                   dict(images=[image_url()] * 4), dict(images=["data:image/png;base64,aGVsbG8="]),
                   dict(images=["data:image/svg+xml;base64,PHN2Zy8+"])):
        user.post(path, dict(good, **change), status=400)
    o = user.post(path, good)["order"]
    assert o["ret"]["fast"] and o["ret"]["due"] - o["ret"]["t"] == 3 * DAY and o["tab"] == "ret"
    user.post(path, good, status=409)
    user.post(f"/api/orders/{oid}/review", {"rating": 5, "text": "tuyệt vời"}, status=409)
    img = user.s.get(srv.url + o["ret"]["imgs"][0])
    assert img.status_code == 200 and img.content[:2] == b"\xff\xd8"
    assert requests.get(srv.url + o["ret"]["imgs"][0]).status_code == 401
    stranger = Client(srv).register("laaa", "0908888888")
    assert stranger.s.get(srv.url + o["ret"]["imgs"][0]).status_code == 404

    ship = dict(carrier="SPX Express", slot="Sáng (8:00 - 12:00)", date=clock.ymd(clock.now_ms()),
                **{"from": "12 Lê Lợi, Quận 1"}, phone="0911222333", waybill="spxvn012345678")
    user.post(path + "/shipment", ship, status=409)  # chưa duyệt
    admin.post(path + "/advance", {"from": 0})
    admin.post(path + "/reject", status=409)
    admin.post(path + "/advance", {"from": 1}, status=409)  # chưa có vận đơn
    assert user.get("/api/me")["notifications"] == 1
    for change in (dict(date="2020-01-01"), dict(date="2027-01-01"), dict(date="abc"), dict(carrier="x"),
                   {"from": "ngan"}, dict(phone="1"), dict(waybill="ab-1")):
        user.post(path + "/shipment", dict(ship, **change), status=400)
    o = user.post(path + "/shipment", ship)["order"]
    assert o["ret"]["ship"]["code"] == "SPXVN012345678" and user.get("/api/me")["notifications"] == 0
    admin.post(path + "/advance", {"from": 1})
    assert (stock(srv, 102), stock(srv, 122)) == (6, 12)  # nhận lại cả quà
    admin.post(path + "/advance", {"from": 1}, status=409)
    assert admin.post(path + "/advance", {"from": 2})["order"]["ret"]["st"] == 3
    assert (stock(srv, 102), stock(srv, 122)) == (6, 12)
    assert next(p for p in user.get("/api/products")["products"] if p["id"] == 102)["sd"] == 0


def test_return_windows(srv, user, admin):
    first, second = delivered_order(user, admin, 105), delivered_order(user, admin, 106)
    advance(5 * DAY)
    user.login("khach", "secret1")
    body = dict(RETURN, reason="Đổi ý", images=[])
    o = user.post(f"/api/orders/{first}/return", body)["order"]
    assert not o["ret"]["fast"] and o["ret"]["due"] - o["ret"]["t"] == 7 * DAY
    admin.login("admin", "admin-password-1")
    o = admin.post(f"/api/orders/{first}/return/reject")["order"]
    assert o["ret"]["rej"]
    admin.post(f"/api/orders/{first}/return/advance", {"from": 0}, status=409)
    advance(26 * DAY)
    user.login("khach", "secret1")
    assert user.get(f"/api/orders/{second}")["order"]["returnWindow"]["expired"]
    user.post(f"/api/orders/{second}/return", body, status=409)


# ---------- Quản trị sản phẩm ----------
def test_admin_products(srv, user, admin):
    pid = admin.post("/api/admin/products", dict(name="VGA <b>mới</b>", price=1_000_000, category="RAM", image=image_url()))["id"]
    p = user.get("/api/products")["products"][0]
    assert p["id"] == pid >= 1000 and p["stock"] == 20 and requests.get(srv.url + p["img"]).status_code == 200
    for bad in (dict(price=0), dict(price=1.5), dict(price=True), dict(stock=-1), {}, dict(image="x")):
        admin.call("PATCH", f"/api/admin/products/{pid}", bad, status=400)
    user.add(pid)
    user.post("/api/wishlist", {"productId": pid, "on": True})
    order = user.order()["order"]
    user.add(pid)
    admin.call("PATCH", f"/api/admin/products/{pid}", {"price": 2_000_000})
    assert user.get("/api/cart")["subtotal"] == 2_000_000
    assert user.get(f"/api/orders/{order['id']}")["order"]["items"][0]["price"] == 1_000_000
    admin.call("DELETE", f"/api/admin/products/{pid}")
    assert not user.get("/api/cart")["lines"] and pid not in [x["id"] for x in user.get("/api/products")["products"]]
    user.post("/api/cart/add", {"productId": pid, "variant": 0}, status=404)
    assert srv.one("SELECT COUNT(*) FROM audit_log WHERE action LIKE 'product.%'") == 3


def test_backup(srv, user, tmp_path):
    import sqlite3
    from manage import backup
    folder = backup(srv.cfg, tmp_path)
    assert sqlite3.connect(folder / "techshop.db").execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2
    assert (folder / "uploads.tar.gz").stat().st_size > 0
    shutil.rmtree(srv.cfg.upload_dir)  # cài mới, chưa có thư mục ảnh
    advance(2000)
    assert (backup(srv.cfg, tmp_path) / "uploads.tar.gz").is_file()


def test_demo_mode(srv):
    set_time(2026, 11, 26, 10, 0)
    demo = Server(DEMO_MODE="1")
    try:
        c = Client(demo).register("thu", "0905555555")
        assert c.post("/api/auth/forgot/send", dict(channel="phone", contact="0905555555"))["demoOtp"]
        c.add(105)
        oid = c.order("bank")["order"]["id"]
        c.post(f"/api/demo/orders/{oid}/pay")
        assert c.get(f"/api/orders/{oid}")["order"]["paid"]
    finally:
        demo.stop()


# ---------- PC Builder / thông số linh kiện ----------
def test_pc_product_specs_are_structured(srv, user):
    products = user.get("/api/products")["products"]
    cpu = next(p for p in products if p["id"] == 126)
    board = next(p for p in products if p["id"] == 127)
    assert cpu["brand"] == "AMD"
    assert cpu["specs"]["socket"] == "AM4"
    assert board["specs"]["memory_type"] == "DDR4"
    assert board["specs"]["form_factor"] == "mATX"


def test_pc_builder_compatibility_and_conflicts(srv, user):
    valid = {"cpu": 126, "motherboard": 127, "ram": 128, "gpu": 109,
             "storage": 133, "psu": 123, "case": 131, "cooler": 132}
    # Khách chưa đăng nhập vẫn có thể thử cấu hình; lưu cấu hình/đặt hàng vẫn cần tài khoản.
    guest = Client(srv)
    checked = guest.post("/api/pc-builder/check", {"components": valid})
    assert checked["compatible"] is True
    guest.post("/api/pc-builder/save", {"components": valid}, status=401)
    checked = user.post("/api/pc-builder/check", {"components": valid})
    assert checked["compatible"] is True
    assert checked["total"] > 0
    assert checked["recommendedPsu"] <= 650

    incompatible = dict(valid, cpu=105)  # CPU AM5 với mainboard AM4
    checked = user.post("/api/pc-builder/check", {"components": incompatible})
    assert checked["compatible"] is False
    assert any("socket" in error.lower() for error in checked["errors"])


def test_pc_builder_save_and_add_whole_build_to_cart(srv, user):
    components = {"cpu": 126, "motherboard": 127, "ram": 128, "gpu": 109,
                  "storage": 133, "psu": 123, "case": 131, "cooler": 132}
    saved = user.post("/api/pc-builder/save", {"components": components, "name": "PC Gaming AM4"})
    assert saved["buildId"] > 0
    builds = user.get("/api/pc-builder/builds")["builds"]
    assert builds[0]["name"] == "PC Gaming AM4"
    assert len(builds[0]["items"]) == 8
    cart = user.post("/api/pc-builder/add-to-cart", {"components": components})
    assert cart["count"] == 8
