"""Nghiệp vụ dùng chung: sản phẩm, giỏ hàng, đơn hàng, đổi trả."""
import json
import secrets

from . import clock, pricing

CATEGORIES = ["PC", "CPU", "Card đồ họa", "Mainboard", "RAM", "Ổ cứng", "Màn hình", "Nguồn - Case - Tản", "Gaming Gear"]
PAY_METHODS = ("cod", "bank", "card")
STEPS = ["Đã đặt hàng", "Đã xác nhận đơn", "Đang chuẩn bị hàng", "Đang giao hàng", "Giao thành công"]
BANK_TTL = clock.DAY
CARD_TTL = 30 * clock.MINUTE

RETURN_WINDOW_DAYS, FAST_DAYS, SLOW_DAYS = 30, 3, 7
PICKUP_GRACE = 3 * clock.DAY
RETURN_REASONS = ["Sản phẩm bị lỗi", "Không đúng mô tả", "Giao thiếu hàng hoặc quà tặng", "Đổi ý", "Lý do khác"]
REASONS_WITHOUT_IMAGE = {"Đổi ý", "Lý do khác"}
CARRIERS = ["SPX Express", "J&T Express", "Bưu điện Việt Nam (VNPost)", "Giao Hàng Nhanh", "Viettel Post", "Ninja Van"]
PICKUP_SLOTS = ["Sáng (8:00 - 12:00)", "Chiều (13:00 - 18:00)"]


def audit(conn, user, action: str, target="", detail="") -> None:
    conn.execute("INSERT INTO audit_log(user_id,action,target,detail,created_at) VALUES(?,?,?,?,?)",
                 (user["id"] if user else None, action, str(target), detail, clock.now_ms()))


# ---------- Sản phẩm ----------
def products(conn, user_id: int) -> list[dict]:
    rows = conn.execute("SELECT * FROM products WHERE active=1 ORDER BY CASE WHEN id>=1000 THEN 0 ELSE 1 END, "
                        "CASE WHEN id>=1000 THEN -id ELSE id END").fetchall()
    ratings = {r["product_id"]: (r["avg"], r["n"]) for r in conn.execute(
        "SELECT product_id, AVG(rating) avg, COUNT(*) n FROM reviews GROUP BY product_id")}
    sold = {r["product_id"]: r["n"] for r in conn.execute(
        "SELECT i.product_id, SUM(i.qty) n FROM order_items i JOIN orders o ON o.id=i.order_id "
        "LEFT JOIN returns r ON r.order_id=o.id "
        "WHERE o.status=4 AND o.cancelled=0 AND i.is_gift=0 AND COALESCE(r.status,0)<2 GROUP BY i.product_id")}
    wish = {r[0] for r in conn.execute("SELECT product_id FROM wishlist WHERE user_id=?", (user_id,))}
    by_id = {r["id"]: r for r in rows}
    specs = {r["product_id"]: dict(r) for r in conn.execute("SELECT * FROM product_specs")}
    out = []
    for r in rows:
        promo = pricing.promo_for(r["category"], r["name"])
        gift = by_id.get(promo["gift"]) if promo else None
        avg, count = ratings.get(r["id"], (0, 0))
        out.append(dict(
            id=r["id"], n=r["name"], c=r["category"], col=r["color"], sp=r["spec"], d=r["description"],
            p=r["price"], o=r["old_price"], stock=r["stock"], v=json.loads(r["variants"]) or None,
            img=f"/media/products/{r['image']}" if r["image"] else "",
            brand=specs.get(r["id"], {}).get("brand", ""),
            specs={**{k: v for k, v in specs.get(r["id"], {}).items() if k not in ("product_id", "attributes_json")},
                   "attributes": json.loads(specs.get(r["id"], {}).get("attributes_json") or "{}")},
            r=round(avg, 1), rc=count, sd=sold.get(r["id"], 0), wish=r["id"] in wish,
            promo=dict(label=promo["label"], giftValue=gift["price"]) if gift else None,
        ))
    return out


# ---------- Giỏ hàng ----------
def cart_view(conn, user_id: int) -> dict:
    rows = conn.execute(
        "SELECT c.product_id, c.variant, c.qty, c.selected, p.name, p.category, p.price, p.variants, p.stock "
        "FROM cart_items c JOIN products p ON p.id=c.product_id WHERE c.user_id=? AND p.active=1 "
        "ORDER BY c.added_at, c.product_id, c.variant", (user_id,)).fetchall()
    lines = []
    for r in rows:
        variants = json.loads(r["variants"])
        if variants and not 0 <= r["variant"] < len(variants):
            continue
        vname, delta = variants[r["variant"]] if variants else ("", 0)
        lines.append(dict(key=f"{r['product_id']}:{r['variant']}", productId=r["product_id"], variant=r["variant"],
                          name=r["name"], category=r["category"], variantName=vname, price=r["price"] + delta,
                          qty=r["qty"], selected=bool(r["selected"]), stock=r["stock"]))
    chosen = [x for x in lines if x["selected"]]
    subtotal = sum(x["price"] * x["qty"] for x in chosen)
    gifts, short, used = [], [], {}
    for promo in pricing.PROMOS:
        want = sum(x["qty"] for x in chosen if promo["test"](x["category"], x["name"]))
        gift = conn.execute("SELECT id,name,stock FROM products WHERE id=? AND active=1", (promo["gift"],)).fetchone()
        if not want or not gift:
            continue
        bought = sum(x["qty"] for x in chosen if x["productId"] == gift["id"])
        qty = min(want, max(0, gift["stock"] - bought - used.get(gift["id"], 0)))
        used[gift["id"]] = used.get(gift["id"], 0) + qty
        if qty:
            gifts.append(dict(productId=gift["id"], name=gift["name"] + " (quà tặng)", qty=qty))
        if qty < want:
            short.append(dict(short=promo["short"], got=qty, want=want))
    return dict(lines=lines, count=sum(x["qty"] for x in lines), selectedCount=sum(x["qty"] for x in chosen),
                subtotal=subtotal, shipping=pricing.shipping_fee(subtotal, len(chosen)),
                freeShipFrom=pricing.FREE_SHIP_FROM, gifts=gifts, giftShort=short)


def quote(conn, user_id: int, coupon: str) -> dict:
    cart = cart_view(conn, user_id)
    now = clock.vn()
    coupon = coupon.strip().upper()
    problem = pricing.code_problem(coupon, cart["subtotal"], now) if coupon else None
    applied = coupon if coupon and not problem else ""
    off = pricing.discount(applied, cart["subtotal"]) if applied else 0
    return dict(cart=cart, coupon=applied, couponError=problem or "",
                couponDesc=pricing.code_def(applied)["desc"] if applied else "",
                discount=off, total=cart["subtotal"] - off + cart["shipping"])


# ---------- Đơn hàng ----------
def new_order_code(conn) -> str:
    while True:
        code = f"DH{secrets.randbelow(10**8):08d}"
        if not conn.execute("SELECT 1 FROM orders WHERE id=? UNION SELECT 1 FROM checkout_codes WHERE code=?",
                            (code, code)).fetchone():
            return code


def restock(conn, order_id: str) -> None:
    order = conn.execute("SELECT user_id FROM orders WHERE id=?", (order_id,)).fetchone()
    for item in conn.execute("SELECT product_id, qty FROM order_items WHERE order_id=?", (order_id,)).fetchall():
        before = conn.execute("SELECT stock FROM products WHERE id=?", (item["product_id"],)).fetchone()
        if not before:
            continue
        after = before["stock"] + item["qty"]
        conn.execute("UPDATE products SET stock=? WHERE id=?", (after, item["product_id"]))
        conn.execute("INSERT INTO stock_movements(product_id,user_id,movement_type,quantity_delta,stock_before,stock_after,note,created_at) VALUES(?,?,?,?,?,?,?,?)",
                     (item["product_id"], order["user_id"] if order else None, "return", item["qty"], before["stock"], after, f"Nhập lại kho do hủy đơn {order_id}", clock.now_ms()))


def cancel_order(conn, order, reason: str) -> None:
    refund = "due" if order["paid"] else "none"
    conn.execute("UPDATE orders SET cancelled=1, cancelled_at=?, cancel_reason=?, refund_state=? WHERE id=?",
                 (clock.now_ms(), reason, refund, order["id"]))
    restock(conn, order["id"])


_EXPIRED = ("SELECT * FROM orders WHERE cancelled=0 AND paid=0 AND "
            "((pay_method='bank' AND created_at<?) OR (pay_method='card' AND created_at<?))")


def expire_orders(db) -> int:
    """Hủy đơn chuyển khoản quá 24 giờ và đơn thẻ quá 30 phút chưa thanh toán, trả hàng về kho."""
    def args():
        now = clock.now_ms()
        return now - BANK_TTL, now - CARD_TTL

    with db.read() as conn:
        if not conn.execute(_EXPIRED + " LIMIT 1", args()).fetchone():
            return 0
    with db.tx() as conn:
        rows = conn.execute(_EXPIRED, args()).fetchall()
        for order in rows:
            cancel_order(conn, order, "expired")
            audit(conn, None, "order.expired", order["id"])
        return len(rows)


def mark_paid(conn, order) -> None:
    """Ghi nhận tiền cho đơn chưa hủy; đơn mới đặt được chuyển sang 'Đã xác nhận'."""
    now = clock.now_ms()
    log = json.loads(order["status_log"])
    status = order["status"]
    if status == 0:
        status = 1
        log[1] = now
    conn.execute("UPDATE orders SET paid=1, paid_at=?, status=?, status_log=? WHERE id=?",
                 (now, status, json.dumps(log), order["id"]))


def waiting_payment(order) -> bool:
    return order["pay_method"] in ("bank", "card") and not order["paid"]


def _tab(order, ret) -> str:
    if order["cancelled"]:
        return ""
    if ret:
        return "ret"
    if waiting_payment(order):
        return "pay"
    if order["status"] < 3:
        return "ship"
    if order["status"] == 3:
        return "recv"
    return "" if order["review"] else "rev"


def serialize_order(conn, order, viewer) -> dict:
    admin = viewer["role"] == "admin"
    oid = order["id"]
    now = clock.now_ms()
    log = json.loads(order["status_log"])
    items = [dict(productId=i["product_id"], n=i["name"], q=i["qty"], price=i["price"], gift=bool(i["is_gift"]))
             for i in conn.execute("SELECT * FROM order_items WHERE order_id=? ORDER BY id", (oid,))]
    edits = conn.execute("SELECT COUNT(*) n, MAX(created_at) t FROM order_edits WHERE order_id=?", (oid,)).fetchone()
    ret = conn.execute("SELECT * FROM returns WHERE order_id=?", (oid,)).fetchone()
    user = conn.execute("SELECT username FROM users WHERE id=?", (order["user_id"],)).fetchone()
    owner = viewer["id"] == order["user_id"]
    live = not order["cancelled"]
    data = dict(
        id=oid, user=user["username"], mine=owner, n=order["name"], p=order["phone"], a=order["address"],
        code=order["coupon"], subtotal=order["subtotal"], discount=order["discount"], ship=order["shipping"],
        total=order["total"], pm=order["pay_method"], paid=bool(order["paid"]), st=order["status"], log=log,
        cx=bool(order["cancelled"]), cancelReason=order["cancel_reason"], refund=order["refund_state"],
        eta=[order["eta_from"], order["eta_to"]], createdAt=order["created_at"], items=items,
        edits=dict(count=edits["n"], last=edits["t"]), reviewed=json.loads(order["review"]) if order["review"] else None,
        payDeadline=order["created_at"] + (CARD_TTL if order["pay_method"] == "card" else BANK_TTL),
        waitPay=waiting_payment(order), tab=_tab(order, ret),
        canCancel=live and owner and order["status"] < 2,
        canEdit=live and order["status"] < 3,
        ret=None, returnWindow=None,
    )
    if live and order["status"] == 4 and not ret and log[4]:
        days = (now - log[4]) / clock.DAY
        data["returnWindow"] = dict(delivered=log[4], end=log[4] + RETURN_WINDOW_DAYS * clock.DAY,
                                    daysLeft=max(0, -int(-(RETURN_WINDOW_DAYS - days) // 1)),
                                    expired=days > RETURN_WINDOW_DAYS, fast=days <= FAST_DAYS)
    if ret:
        rlog = json.loads(ret["status_log"])
        pickup_max = max(ret["due_at"], (rlog[1] or 0) + PICKUP_GRACE)
        data["ret"] = dict(
            t=ret["created_at"], reason=ret["reason"], note=ret["note"], acct=ret["account"],
            imgs=[f"/api/orders/{oid}/return/images/{i}" for i in range(len(json.loads(ret["images"])))],
            fast=bool(ret["fast"]), due=ret["due_at"], st=ret["status"], log=rlog,
            rej=ret["rejected_at"] is not None, rejT=ret["rejected_at"],
            ship=json.loads(ret["shipment"]) if ret["shipment"] else None,
            pickupMin=clock.ymd(now), pickupMax=clock.ymd(pickup_max),
            late=ret["rejected_at"] is None and ret["status"] < 3 and now > ret["due_at"])
    if admin:
        data["payments"] = [dict(provider=e["provider"], amount=e["amount"], result=e["result"], t=e["created_at"])
                            for e in conn.execute("SELECT * FROM payment_events WHERE order_id=? ORDER BY id", (oid,))]
    return data


def notification_count(conn, user_id: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM returns r JOIN orders o ON o.id=r.order_id "
        "WHERE o.user_id=? AND r.status=1 AND r.rejected_at IS NULL AND r.shipment IS NULL", (user_id,)).fetchone()[0]
