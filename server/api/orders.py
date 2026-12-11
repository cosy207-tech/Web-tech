"""Theo dõi và xử lý đơn hàng, đánh giá, đổi trả và hoàn tiền."""
import json
import re
from datetime import datetime

from starlette.responses import FileResponse

from .. import clock, services, uploads, validate as v, vnpay
from ..errors import ApiError
from ..web import LARGE_BODY, route

NOT_FOUND = "Không tìm thấy đơn hàng."
STALE = "Đơn hàng vừa được cập nhật. Vui lòng xem lại trạng thái mới nhất."


def _order(conn, ctx, owner_only: bool = False):
    row = conn.execute("SELECT * FROM orders WHERE id=?", (ctx.params["oid"],)).fetchone()
    # Đơn của người khác trả về "không tìm thấy" để không lộ mã đơn.
    if not row or (row["user_id"] != ctx.user["id"] and (owner_only or not ctx.is_admin)):
        raise ApiError(404, NOT_FOUND)
    return row


def _result(conn, ctx, oid: str) -> dict:
    row = conn.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    return dict(order=services.serialize_order(conn, row, ctx.user))


@route("GET", "/api/orders")
def list_orders(ctx):
    services.expire_orders(ctx.db)
    everything = ctx.query.get("scope") == "all"
    if everything and not ctx.is_admin:
        raise ApiError(403, "Chức năng chỉ dành cho quản trị viên.")
    try:
        offset = max(0, min(int(ctx.query.get("offset", "0")), 10**9))
    except ValueError:
        offset = 0
    size = 30 if everything else 500
    where, args = ("", []) if everything else ("WHERE user_id=?", [ctx.user["id"]])
    with ctx.db.read() as conn:
        rows = conn.execute(f"SELECT * FROM orders {where} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                            (*args, size + 1, offset)).fetchall()
        return dict(orders=[services.serialize_order(conn, r, ctx.user) for r in rows[:size]], more=len(rows) > size)


@route("GET", "/api/orders/{oid}")
def get_order(ctx):
    services.expire_orders(ctx.db)
    with ctx.db.read() as conn:
        _order(conn, ctx)
        return _result(conn, ctx, ctx.params["oid"])


@route("POST", "/api/orders/{oid}/cancel")
def cancel(ctx):
    services.expire_orders(ctx.db)
    with ctx.db.tx() as conn:
        order = _order(conn, ctx, owner_only=True)
        if order["cancelled"] or order["status"] >= 2:
            raise ApiError(409, "Đơn hàng không còn hủy được. Vui lòng liên hệ shop nếu cần hỗ trợ.")
        services.cancel_order(conn, order, "customer")
        services.audit(conn, ctx.user, "order.cancel", order["id"])
        return _result(conn, ctx, order["id"])


@route("POST", "/api/orders/{oid}/delivery")
def edit_delivery(ctx):
    with ctx.db.tx() as conn:
        order = _order(conn, ctx)
        if order["cancelled"] or order["status"] >= 3:
            raise ApiError(409, "Đơn đã bàn giao cho đơn vị vận chuyển hoặc đã hủy nên không thể thay đổi thông tin nhận hàng.")
        name, phone, address = v.delivery(ctx.body)
        old = (order["name"], order["phone"], order["address"])
        if (name, phone, address) != old:
            conn.execute("INSERT INTO order_edits(order_id,user_id,old_value,created_at) VALUES(?,?,?,?)",
                         (order["id"], ctx.user["id"], json.dumps(dict(zip(("n", "p", "a"), old)), ensure_ascii=False), clock.now_ms()))
            conn.execute("UPDATE orders SET name=?, phone=?, address=? WHERE id=?", (name, phone, address, order["id"]))
        return _result(conn, ctx, order["id"])


@route("POST", "/api/orders/{oid}/advance", auth="admin")
def advance(ctx):
    current = v.integer(ctx.body, "from", 0, 3)
    services.expire_orders(ctx.db)
    with ctx.db.tx() as conn:
        order = _order(conn, ctx)
        if order["cancelled"] or order["status"] != current:
            raise ApiError(409, STALE)
        if services.waiting_payment(order):
            raise ApiError(409, "Đơn chưa nhận được tiền nên chưa thể xác nhận hay chuẩn bị hàng.")
        status, now = current + 1, clock.now_ms()
        log = json.loads(order["status_log"])
        log[status] = now
        conn.execute("UPDATE orders SET status=?, status_log=? WHERE id=?", (status, json.dumps(log), order["id"]))
        if status == 4 and order["pay_method"] == "cod":
            conn.execute("UPDATE orders SET paid=1, paid_at=? WHERE id=?", (now, order["id"]))
        services.audit(conn, ctx.user, "order.advance", order["id"], f"{current}->{status}")
        return _result(conn, ctx, order["id"])


@route("POST", "/api/orders/{oid}/confirm-payment", auth="admin")
def confirm_payment(ctx):
    services.expire_orders(ctx.db)
    with ctx.db.tx() as conn:
        order = _order(conn, ctx)
        if order["cancelled"] or order["paid"] or order["pay_method"] != "bank":
            raise ApiError(409, STALE)
        services.mark_paid(conn, order)
        services.audit(conn, ctx.user, "order.confirm_payment", order["id"], str(order["total"]))
        return _result(conn, ctx, order["id"])


@route("POST", "/api/orders/{oid}/refunded", auth="admin")
def refunded(ctx):
    """Đánh dấu đã hoàn tiền cho đơn hủy (hoặc đơn hết hạn đã nhận được tiền muộn)."""
    with ctx.db.tx() as conn:
        order = _order(conn, ctx)
        if order["refund_state"] != "due":
            raise ApiError(409, STALE)
        conn.execute("UPDATE orders SET refund_state='done' WHERE id=?", (order["id"],))
        services.audit(conn, ctx.user, "order.refunded", order["id"])
        return _result(conn, ctx, order["id"])


@route("POST", "/api/orders/{oid}/pay")
def pay_again(ctx):
    services.expire_orders(ctx.db)
    with ctx.db.read() as conn:
        order = _order(conn, ctx, owner_only=True)
    if not ctx.cfg.card_enabled or order["pay_method"] != "card" or order["paid"] or order["cancelled"]:
        raise ApiError(409, "Đơn hàng này không thể thanh toán thẻ.")
    return dict(payUrl=vnpay.payment_url(ctx.cfg, order, ctx.ip))


@route("POST", "/api/orders/{oid}/review")
def review(ctx):
    rating = v.integer(ctx.body, "rating", 1, 5, "Vui lòng chấm từ 1 đến 5 sao.")
    content = v.text(ctx.body, "text", 200)
    if len(content) < 5:
        raise ApiError(400, "Vui lòng viết nhận xét tối thiểu 5 ký tự.")
    with ctx.db.tx() as conn:
        order = _order(conn, ctx, owner_only=True)
        has_return = conn.execute("SELECT 1 FROM returns WHERE order_id=?", (order["id"],)).fetchone()
        if order["cancelled"] or order["status"] < 4 or order["review"] or has_return:
            raise ApiError(409, "Đơn hàng này không thể đánh giá.")
        now = clock.now_ms()
        for row in conn.execute("SELECT DISTINCT product_id FROM order_items WHERE order_id=? AND is_gift=0", (order["id"],)).fetchall():
            conn.execute("INSERT INTO reviews(product_id,order_id,user_id,rating,text,created_at) VALUES(?,?,?,?,?,?)",
                         (row["product_id"], order["id"], ctx.user["id"], rating, content, now))
        conn.execute("UPDATE orders SET review=? WHERE id=?",
                     (json.dumps(dict(t=now, sc=rating, text=content), ensure_ascii=False), order["id"]))
        return _result(conn, ctx, order["id"])


# ---------- Đổi trả ----------
def _check_returnable(conn, order) -> float:
    if order["cancelled"] or order["status"] < 4:
        raise ApiError(409, "Bạn có thể yêu cầu sau khi đơn được giao thành công.")
    if conn.execute("SELECT 1 FROM returns WHERE order_id=?", (order["id"],)).fetchone():
        raise ApiError(409, "Đơn hàng này đã có yêu cầu đổi trả.")
    days = (clock.now_ms() - json.loads(order["status_log"])[4]) / clock.DAY
    if days > services.RETURN_WINDOW_DAYS:
        raise ApiError(409, "Đã quá hạn đổi trả 30 ngày.")
    return days


@route("POST", "/api/orders/{oid}/return", max_body=LARGE_BODY)
def request_return(ctx):
    b = ctx.body
    reason = v.text(b, "reason", 60)
    note = v.text(b, "note", 300)
    account = v.text(b, "account", 120)
    images = b.get("images", [])
    with ctx.db.read() as conn:
        order = _order(conn, ctx, owner_only=True)
        _check_returnable(conn, order)
    if reason not in services.RETURN_REASONS:
        raise ApiError(400, "Lý do đổi trả không hợp lệ.")
    if len(note) < 10:
        raise ApiError(400, "Vui lòng mô tả chi tiết vấn đề (tối thiểu 10 ký tự).")
    if not isinstance(images, list) or len(images) > 3:
        raise ApiError(400, "Chỉ được gửi tối đa 3 ảnh.")
    if reason not in services.REASONS_WITHOUT_IMAGE and not images:
        raise ApiError(400, "Vui lòng đính kèm ít nhất 1 hình ảnh sản phẩm để shop kiểm tra.")
    needs_account = order["pay_method"] != "card"
    if needs_account and len(account) < 8:
        raise ApiError(400, "Vui lòng nhập tài khoản nhận hoàn tiền (ngân hàng, số tài khoản, tên chủ tài khoản).")
    decoded = [uploads.decode_image(x) for x in images]
    folder = ctx.cfg.upload_dir / "returns"
    saved: list[str] = []
    try:
        saved = [uploads.save(folder, data) for data in decoded]
        with ctx.db.tx() as conn:
            order = _order(conn, ctx, owner_only=True)
            days = _check_returnable(conn, order)
            fast, now = days <= services.FAST_DAYS, clock.now_ms()
            due = now + (services.FAST_DAYS if fast else services.SLOW_DAYS) * clock.DAY
            conn.execute("INSERT INTO returns(order_id,reason,note,images,account,fast,due_at,status_log,created_at) "
                         "VALUES(?,?,?,?,?,?,?,?,?)",
                         (order["id"], reason, note, json.dumps(saved), account if needs_account else "", int(fast), due,
                          json.dumps([now, None, None, None]), now))
            return _result(conn, ctx, order["id"])
    except BaseException:
        for name in saved:
            (folder / name).unlink(missing_ok=True)
        raise


@route("GET", "/api/orders/{oid}/return/images/{index}")
def return_image(ctx):
    with ctx.db.read() as conn:
        _order(conn, ctx)
        row = conn.execute("SELECT images FROM returns WHERE order_id=?", (ctx.params["oid"],)).fetchone()
    names = json.loads(row["images"]) if row else []
    index = ctx.params["index"]
    if index not in {str(i) for i in range(len(names))}:
        raise ApiError(404, "Không tìm thấy hình ảnh.")
    path = ctx.cfg.upload_dir / "returns" / names[int(index)]
    if not path.is_file():
        raise ApiError(404, "Không tìm thấy hình ảnh.")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


def _active_return(conn, oid: str):
    row = conn.execute("SELECT * FROM returns WHERE order_id=?", (oid,)).fetchone()
    if not row or row["rejected_at"] is not None or row["status"] >= 3:
        raise ApiError(409, STALE)
    return row


@route("POST", "/api/orders/{oid}/return/advance", auth="admin")
def return_advance(ctx):
    current = v.integer(ctx.body, "from", 0, 2)
    with ctx.db.tx() as conn:
        order = _order(conn, ctx)
        ret = _active_return(conn, order["id"])
        if ret["status"] != current:
            raise ApiError(409, STALE)
        if current == 1 and not ret["shipment"]:
            raise ApiError(409, "Chờ khách gửi thông tin vận chuyển trả hàng.")
        status = current + 1
        log = json.loads(ret["status_log"])
        log[status] = clock.now_ms()
        conn.execute("UPDATE returns SET status=?, status_log=? WHERE order_id=?", (status, json.dumps(log), order["id"]))
        if status == 2:  # đã nhận lại hàng: cộng kho đúng một lần
            services.restock(conn, order["id"])
        services.audit(conn, ctx.user, "return.advance", order["id"], f"{current}->{status}")
        return _result(conn, ctx, order["id"])


@route("POST", "/api/orders/{oid}/return/reject", auth="admin")
def return_reject(ctx):
    with ctx.db.tx() as conn:
        order = _order(conn, ctx)
        ret = _active_return(conn, order["id"])
        if ret["status"] != 0:
            raise ApiError(409, "Chỉ từ chối được yêu cầu chưa duyệt.")
        conn.execute("UPDATE returns SET rejected_at=? WHERE order_id=?", (clock.now_ms(), order["id"]))
        services.audit(conn, ctx.user, "return.reject", order["id"])
        return _result(conn, ctx, order["id"])


@route("POST", "/api/orders/{oid}/return/shipment")
def return_shipment(ctx):
    b = ctx.body
    carrier, slot = v.text(b, "carrier", 60), v.text(b, "slot", 60)
    date, origin = v.text(b, "date", 10), v.text(b, "from", 250)
    phone = v.norm_phone(v.text(b, "phone", 20))
    waybill = v.text(b, "waybill", 30).upper()
    with ctx.db.tx() as conn:
        order = _order(conn, ctx, owner_only=True)
        ret = _active_return(conn, order["id"])
        if ret["status"] != 1 or ret["shipment"]:
            raise ApiError(409, STALE)
        now = clock.now_ms()
        approved = json.loads(ret["status_log"])[1]
        latest = max(ret["due_at"], approved + services.PICKUP_GRACE)
        try:
            valid = datetime.strptime(date, "%Y-%m-%d").strftime("%Y-%m-%d") == date
        except ValueError:
            valid = False
        if not valid or not clock.ymd(now) <= date <= clock.ymd(latest):
            raise ApiError(400, f"Ngày hẹn lấy hàng phải từ hôm nay đến hết {clock.dmy(latest)}.")
        if carrier not in services.CARRIERS or slot not in services.PICKUP_SLOTS:
            raise ApiError(400, "Đơn vị vận chuyển hoặc khung giờ không hợp lệ.")
        if len(origin) < 8:
            raise ApiError(400, "Vui lòng nhập địa chỉ lấy hàng đầy đủ.")
        if not v.is_phone(phone):
            raise ApiError(400, "Số điện thoại liên hệ chưa hợp lệ.")
        if not re.fullmatch(r"[A-Z0-9]{8,20}", waybill):
            raise ApiError(400, "Mã vận đơn gồm 8-20 ký tự chữ và số (ví dụ: SPXVN012345678).")
        shipment = dict(carrier=carrier, date=date, slot=slot, **{"from": origin}, phone=phone,
                        to=ctx.cfg.return_address, code=waybill, orderId=order["id"], t=now)
        conn.execute("UPDATE returns SET shipment=? WHERE order_id=?", (json.dumps(shipment, ensure_ascii=False), order["id"]))
        return _result(conn, ctx, order["id"])


# ---------- Bảo hành ----------
WARRANTY_STATUSES = {"received", "checking", "repairing", "done", "rejected"}

@route("GET", "/api/orders/{oid}/warranty")
def warranty_list(ctx):
    with ctx.db.read() as conn:
        order = _order(conn, ctx, owner_only=True)
        claims = conn.execute("SELECT w.*,p.name product_name FROM warranty_claims w JOIN products p ON p.id=w.product_id WHERE w.order_id=? ORDER BY w.id DESC", (order["id"],)).fetchall()
    return {"claims":[dict(r) for r in claims]}

@route("POST", "/api/orders/{oid}/warranty")
def warranty_request(ctx):
    product_id = v.integer(ctx.body, "productId", 1, 2**31-1)
    reason = v.text(ctx.body, "reason", 60)
    description = v.text(ctx.body, "description", 500)
    if reason not in ("Lỗi kỹ thuật", "Không lên nguồn", "Hoạt động không ổn định", "Lỗi ngoại hình khi nhận hàng", "Khác"):
        raise ApiError(400, "Lý do bảo hành không hợp lệ.")
    if len(description) < 10:
        raise ApiError(400, "Vui lòng mô tả lỗi tối thiểu 10 ký tự.")
    with ctx.db.tx() as conn:
        order = _order(conn, ctx, owner_only=True)
        if order["cancelled"] or order["status"] != 4:
            raise ApiError(409, "Chỉ có thể gửi yêu cầu bảo hành sau khi đơn giao thành công.")
        delivered = json.loads(order["status_log"])[4]
        item = conn.execute("SELECT oi.product_id,p.name,COALESCE(ps.warranty_months,12) warranty_months FROM order_items oi JOIN products p ON p.id=oi.product_id LEFT JOIN product_specs ps ON ps.product_id=p.id WHERE oi.order_id=? AND oi.product_id=? AND oi.is_gift=0", (order["id"], product_id)).fetchone()
        if not item:
            raise ApiError(400, "Sản phẩm không thuộc đơn hàng này.")
        months = max(0, min(120, item["warranty_months"]))
        if months == 0 or clock.now_ms() > delivered + months * 30 * clock.DAY:
            raise ApiError(409, "Sản phẩm đã hết thời hạn bảo hành theo thông tin hiện có.")
        if conn.execute("SELECT 1 FROM warranty_claims WHERE order_id=? AND product_id=? AND status NOT IN ('done','rejected')", (order["id"], product_id)).fetchone():
            raise ApiError(409, "Sản phẩm này đang có yêu cầu bảo hành được xử lý.")
        now = clock.now_ms()
        cur = conn.execute("INSERT INTO warranty_claims(order_id,user_id,product_id,reason,description,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                           (order["id"], ctx.user["id"], product_id, reason, description, now, now))
        services.audit(conn, ctx.user, "warranty.create", str(cur.lastrowid), order["id"])
        return {"ok":True,"claimId":cur.lastrowid,"status":"received"}

@route("GET", "/api/admin/warranty", auth="admin")
def admin_warranty_list(ctx):
    with ctx.db.read() as conn:
        rows = conn.execute("SELECT w.*,p.name product_name,u.username,o.phone customer_phone FROM warranty_claims w JOIN products p ON p.id=w.product_id JOIN users u ON u.id=w.user_id JOIN orders o ON o.id=w.order_id ORDER BY CASE w.status WHEN 'received' THEN 0 WHEN 'checking' THEN 1 WHEN 'repairing' THEN 2 ELSE 3 END,w.created_at DESC LIMIT 300").fetchall()
    return {"claims":[dict(r) for r in rows]}

@route("POST", "/api/admin/warranty/{claim_id}/status", auth="admin")
def admin_warranty_update(ctx):
    status = v.text(ctx.body, "status", 20)
    note = v.text(ctx.body, "note", 300)
    if status not in WARRANTY_STATUSES:
        raise ApiError(400, "Trạng thái bảo hành không hợp lệ.")
    with ctx.db.tx() as conn:
        row = conn.execute("SELECT * FROM warranty_claims WHERE id=?", (ctx.params["claim_id"],)).fetchone()
        if not row:
            raise ApiError(404, "Không tìm thấy yêu cầu bảo hành.")
        conn.execute("UPDATE warranty_claims SET status=?,admin_note=?,updated_at=? WHERE id=?", (status,note,clock.now_ms(),row["id"]))
        services.audit(conn, ctx.user, "warranty.update", str(row["id"]), f"{row['status']}->{status}; {note}")
    return {"ok":True}
