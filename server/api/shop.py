"""Cấu hình, sản phẩm, yêu thích, giỏ hàng, mã giảm giá, đặt hàng."""
import json
import sqlite3

from starlette.responses import JSONResponse

from .. import clock, pricing, services, validate as v, vnpay
from ..errors import ApiError
from ..web import route


@route("GET", "/api/health", auth=None)
def health(ctx):
    with ctx.db.read() as conn:
        conn.execute("SELECT 1 FROM products LIMIT 1").fetchone()
    return {"status": "ok"}


@route("GET", "/api/config", auth=None)
def config(ctx):
    c = ctx.cfg
    methods = ["cod"] + (["bank"] if c.bank_enabled else []) + (["card"] if c.card_enabled else [])
    return dict(
        demo=c.demo, categories=services.CATEGORIES, carriers=services.CARRIERS, pickupSlots=services.PICKUP_SLOTS,
        returnReasons=services.RETURN_REASONS, returnAddress=c.return_address, payMethods=methods,
        bank=dict(name=c.bank_name, account=c.bank_account, holder=c.bank_holder) if c.bank_enabled else None,
        otpChannels=c.otp_channels, hotlineSales=c.hotline_sales, hotlineWarranty=c.hotline_warranty)


@route("GET", "/api/sale", auth=None)
def sale(ctx):
    now = clock.vn()
    label = pricing.sale_label(now)
    slot_end = now.replace(hour=now.hour // 3 * 3, minute=0, second=0, microsecond=0)
    return dict(label=label, now=clock.now_ms(), slotEndsAt=int(slot_end.timestamp() * 1000) + 3 * clock.HOUR,
                next=pricing.next_sale(now))


@route("GET", "/api/products", auth=None)
def list_products(ctx):
    services.expire_orders(ctx.db)
    with ctx.db.read() as conn:
        return dict(products=services.products(conn, ctx.user["id"] if ctx.user else 0))


def _product(conn, value) -> sqlite3.Row:
    try:
        pid = int(value)
    except (TypeError, ValueError):
        raise ApiError(400, "Sản phẩm không hợp lệ.") from None
    row = conn.execute("SELECT * FROM products WHERE id=? AND active=1", (pid,)).fetchone() if 0 < pid < 2**53 else None
    if not row:
        raise ApiError(404, "Sản phẩm không còn được bán.")
    return row


@route("GET", "/api/products/{pid}/reviews", auth=None)
def reviews(ctx):
    with ctx.db.read() as conn:
        product = _product(conn, ctx.params["pid"])
        rows = conn.execute("SELECT u.username, r.rating, r.text, r.created_at FROM reviews r JOIN users u ON u.id=r.user_id "
                            "WHERE r.product_id=? ORDER BY r.id DESC LIMIT 100", (product["id"],)).fetchall()
    return dict(reviews=[dict(user=r["username"], rating=r["rating"], text=r["text"], t=r["created_at"]) for r in rows])


@route("POST", "/api/wishlist")
def wishlist(ctx):
    on = ctx.body.get("on")
    if not isinstance(on, bool):
        raise ApiError(400, "Dữ liệu gửi lên không hợp lệ.")
    with ctx.db.tx() as conn:
        product = _product(conn, ctx.body.get("productId"))
        key = (ctx.user["id"], product["id"])
        if on:
            conn.execute("INSERT OR IGNORE INTO wishlist VALUES(?,?)", key)
        else:
            conn.execute("DELETE FROM wishlist WHERE user_id=? AND product_id=?", key)
    return {"ok": True}


# ---------- Giỏ hàng ----------
@route("GET", "/api/cart")
def get_cart(ctx):
    with ctx.db.read() as conn:
        return services.cart_view(conn, ctx.user["id"])


def _in_cart(conn, uid: int, pid: int) -> int:
    return conn.execute("SELECT COALESCE(SUM(qty),0) FROM cart_items WHERE user_id=? AND product_id=?", (uid, pid)).fetchone()[0]


@route("POST", "/api/cart/add")
def cart_add(ctx):
    variant = v.integer(ctx.body, "variant", 0, 50)
    buy_now = ctx.body.get("buyNow") is True
    uid = ctx.user["id"]
    with ctx.db.tx() as conn:
        product = _product(conn, ctx.body.get("productId"))
        variants = json.loads(product["variants"])
        if variant >= max(1, len(variants)):
            raise ApiError(400, "Phiên bản sản phẩm không hợp lệ.")
        if _in_cart(conn, uid, product["id"]) >= product["stock"]:
            raise ApiError(409, f"Sản phẩm này chỉ còn {product['stock']} trong kho.")
        conn.execute("INSERT INTO cart_items VALUES(?,?,?,1,1,?) ON CONFLICT(user_id,product_id,variant) "
                     "DO UPDATE SET qty=qty+1, selected=1", (uid, product["id"], variant, clock.now_ms()))
        if buy_now:
            conn.execute("UPDATE cart_items SET selected=(product_id=? AND variant=?) WHERE user_id=?",
                         (product["id"], variant, uid))
        return services.cart_view(conn, uid)


def _key(body) -> tuple[int, int]:
    try:
        pid, variant = v.text(body, "key", 40).split(":")
        pid, variant = int(pid), int(variant)
        if not (0 <= pid < 2**53 and 0 <= variant <= 50):
            raise ValueError
        return pid, variant
    except ValueError:
        raise ApiError(400, "Sản phẩm không hợp lệ.") from None


@route("POST", "/api/cart/qty")
def cart_qty(ctx):
    delta = v.integer(ctx.body, "delta", -1, 1)
    pid, variant = _key(ctx.body)
    uid = ctx.user["id"]
    with ctx.db.tx() as conn:
        row = conn.execute("SELECT qty FROM cart_items WHERE user_id=? AND product_id=? AND variant=?", (uid, pid, variant)).fetchone()
        if row:
            if delta > 0 and _in_cart(conn, uid, pid) >= _product(conn, pid)["stock"]:
                raise ApiError(409, "Sản phẩm này đã đạt số lượng tối đa trong kho.")
            if row["qty"] + delta <= 0:
                conn.execute("DELETE FROM cart_items WHERE user_id=? AND product_id=? AND variant=?", (uid, pid, variant))
            else:
                conn.execute("UPDATE cart_items SET qty=qty+? WHERE user_id=? AND product_id=? AND variant=?", (delta, uid, pid, variant))
        return services.cart_view(conn, uid)


@route("POST", "/api/cart/select")
def cart_select(ctx):
    selected = ctx.body.get("selected")
    if not isinstance(selected, bool):
        raise ApiError(400, "Dữ liệu gửi lên không hợp lệ.")
    uid = ctx.user["id"]
    with ctx.db.tx() as conn:
        if ctx.body.get("all") is True:
            conn.execute("UPDATE cart_items SET selected=? WHERE user_id=?", (int(selected), uid))
        else:
            pid, variant = _key(ctx.body)
            conn.execute("UPDATE cart_items SET selected=? WHERE user_id=? AND product_id=? AND variant=?", (int(selected), uid, pid, variant))
        return services.cart_view(conn, uid)


# ---------- Thanh toán ----------
@route("GET", "/api/coupons")
def coupons(ctx):
    with ctx.db.read() as conn:
        subtotal = services.cart_view(conn, ctx.user["id"])["subtotal"]
    now = clock.vn()
    label = pricing.sale_label(now)
    title = "Mã giảm giá ngày thường"
    if label:
        start = now.hour // 3 * 3
        title = f"⚡ {label}: mã khung giờ {start}h-{(start + 3) % 24}h"
    return dict(title=title, sale=bool(label), codes=pricing.coupon_list(subtotal, now))


@route("POST", "/api/checkout/start")
def checkout_start(ctx):
    """Giữ trước mã đơn (dùng làm nội dung chuyển khoản và chống đặt trùng)."""
    uid = ctx.user["id"]
    with ctx.db.tx() as conn:
        if not services.cart_view(conn, uid)["selectedCount"]:
            raise ApiError(400, "Hãy tích chọn ít nhất một sản phẩm để thanh toán.")
        row = conn.execute("SELECT code FROM checkout_codes WHERE user_id=?", (uid,)).fetchone()
        code = row["code"] if row else services.new_order_code(conn)
        if not row:
            conn.execute("INSERT INTO checkout_codes VALUES(?,?,?)", (code, uid, clock.now_ms()))
    return dict(code=code)


@route("POST", "/api/checkout/quote")
def checkout_quote(ctx):
    coupon = v.text(ctx.body, "coupon", 30)
    with ctx.db.read() as conn:
        return services.quote(conn, ctx.user["id"], coupon)


@route("POST", "/api/orders")
def create_order(ctx):
    b = ctx.body
    code = v.text(b, "code", 20)
    name, phone, address = v.delivery(b)
    method = v.text(b, "payMethod", 10)
    coupon = v.text(b, "coupon", 30).upper()
    expected = v.integer(b, "expectedTotal", 0, 10**13, "Tổng tiền không hợp lệ.")
    cfg = ctx.cfg
    enabled = {"cod": True, "bank": cfg.bank_enabled, "card": cfg.card_enabled}
    if not enabled.get(method):
        raise ApiError(400, "Phương thức thanh toán không được hỗ trợ.")
    uid = ctx.user["id"]
    services.expire_orders(ctx.db)

    with ctx.db.tx() as conn:
        existing = conn.execute("SELECT * FROM orders WHERE id=? AND user_id=?", (code, uid)).fetchone()
        if existing:  # bấm hai lần hoặc gửi lại do mất mạng
            order = existing
        else:
            if method == "bank" and b.get("bankConfirmed") is not True:
                raise ApiError(400, "Hãy chuyển khoản theo thông tin ngân hàng, rồi tích \"Tôi đã chuyển khoản\".")
            if not conn.execute("SELECT 1 FROM checkout_codes WHERE code=? AND user_id=?", (code, uid)).fetchone():
                raise ApiError(409, "Phiên thanh toán đã hết hạn. Vui lòng quay lại giỏ hàng và thanh toán lại.", restart=True)
            q = services.quote(conn, uid, coupon)
            cart = q["cart"]
            chosen = [x for x in cart["lines"] if x["selected"]]
            if not chosen:
                raise ApiError(400, "Chưa có sản phẩm nào được chọn để thanh toán.")
            if q["couponError"]:
                raise ApiError(409, f"Mã giảm giá {coupon} không còn hiệu lực nên chưa được áp dụng. Vui lòng kiểm tra lại tổng tiền.",
                               couponRemoved=True, reason=q["couponError"])
            need: dict[int, int] = {}
            for x in chosen:
                need[x["productId"]] = need.get(x["productId"], 0) + x["qty"]
            for g in cart["gifts"]:
                need[g["productId"]] = need.get(g["productId"], 0) + g["qty"]
            for pid, qty in need.items():
                p = conn.execute("SELECT name, stock FROM products WHERE id=?", (pid,)).fetchone()
                if p["stock"] < qty:
                    raise ApiError(409, f"\"{p['name']}\" không đủ hàng (còn {p['stock']}). Vui lòng giảm số lượng trong giỏ.")
            if q["total"] != expected:
                raise ApiError(409, "Giá hoặc ưu đãi vừa thay đổi. Vui lòng kiểm tra lại tổng tiền rồi xác nhận.", priceChanged=True)
            if method == "card" and q["total"] < 5000:
                raise ApiError(400, "Giá trị đơn quá nhỏ để thanh toán thẻ.")
            for pid, qty in need.items():
                before = conn.execute("SELECT stock FROM products WHERE id=?", (pid,)).fetchone()["stock"]
                conn.execute("UPDATE products SET stock=stock-? WHERE id=?", (qty, pid))
                conn.execute("INSERT INTO stock_movements(product_id,user_id,movement_type,quantity_delta,stock_before,stock_after,note,created_at) VALUES(?,?,?,?,?,?,?,?)",
                             (pid, uid, "sale", -qty, before, before-qty, f"Xuất kho cho đơn {code}", clock.now_ms()))
            now = clock.now_ms()
            conn.execute(
                "INSERT INTO orders(id,user_id,name,phone,address,coupon,subtotal,discount,shipping,total,pay_method,"
                "status_log,eta_from,eta_to,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (code, uid, name, phone, address, q["coupon"], cart["subtotal"], q["discount"], cart["shipping"], q["total"],
                 method, json.dumps([now, None, None, None, None]), now + 2 * clock.DAY, now + 4 * clock.DAY, now))
            rows = [(code, x["productId"], x["name"] + (f" ({x['variantName']})" if x["variantName"] else ""),
                     x["qty"], x["price"], 0) for x in chosen]
            rows += [(code, g["productId"], g["name"], g["qty"], 0, 1) for g in cart["gifts"]]
            conn.executemany("INSERT INTO order_items(order_id,product_id,name,qty,price,is_gift) VALUES(?,?,?,?,?,?)", rows)
            # Điền hồ sơ còn trống từ thông tin nhận hàng.
            me = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            new_phone = me["phone"]
            if not new_phone and not conn.execute("SELECT 1 FROM users WHERE phone=?", (phone,)).fetchone():
                new_phone = phone
            conn.execute("UPDATE users SET full_name=?, phone=?, address=? WHERE id=?",
                         (me["full_name"] or name, new_phone, me["address"] or address, uid))
            conn.execute("DELETE FROM cart_items WHERE user_id=? AND selected=1", (uid,))
            conn.execute("DELETE FROM checkout_codes WHERE user_id=?", (uid,))
            order = conn.execute("SELECT * FROM orders WHERE id=?", (code,)).fetchone()
        result = dict(order=services.serialize_order(conn, order, ctx.user))

    if order["pay_method"] == "card" and not order["paid"] and not order["cancelled"]:
        result["payUrl"] = vnpay.payment_url(cfg, order, ctx.ip)
    return JSONResponse(result, status_code=200 if existing else 201)
