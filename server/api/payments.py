"""Thông báo thanh toán từ VNPAY và dịch vụ báo biến động số dư; công cụ chế độ thử."""
import hmac
import json
import re

from starlette.responses import RedirectResponse

from .. import clock, services, validate as v, vnpay
from ..errors import ApiError
from ..web import route


def _record(conn, provider: str, txn: str, order_id: str, amount: int, result: str, raw: dict) -> None:
    conn.execute(
        "INSERT INTO payment_events(provider,txn_id,order_id,amount,result,raw,created_at) VALUES(?,?,?,?,?,?,?) "
        "ON CONFLICT(provider,txn_id) DO UPDATE SET result=excluded.result, raw=excluded.raw",
        (provider, txn, order_id, amount, result, json.dumps(raw, ensure_ascii=False)[:4000], clock.now_ms()))


def _receive_money(conn, order) -> str:
    """Tiền đã về cho một đơn chưa thanh toán."""
    if order["cancelled"]:
        conn.execute("UPDATE orders SET paid=1, paid_at=?, refund_state='due' WHERE id=?", (clock.now_ms(), order["id"]))
        return "refund_due"
    services.mark_paid(conn, order)
    return "paid"


@route("GET", "/api/payments/vnpay/ipn", auth=None, csrf=False)
def vnpay_ipn(ctx):
    reply = lambda code, message: {"RspCode": code, "Message": message}
    params = dict(ctx.query)
    if not ctx.cfg.card_enabled or not vnpay.verify(ctx.cfg.vnp_hash_secret, params) \
            or params.get("vnp_TmnCode") != ctx.cfg.vnp_tmn_code:
        return reply("97", "Invalid signature")
    try:
        txn = params.get("vnp_TxnRef", "")
        oid = txn.split("T")[0]
        success = params.get("vnp_ResponseCode") == "00" and params.get("vnp_TransactionStatus") == "00"
        services.expire_orders(ctx.db)
        with ctx.db.tx() as conn:
            order = conn.execute("SELECT * FROM orders WHERE id=? AND pay_method='card'", (oid,)).fetchone()
            if not order:
                return reply("01", "Order not found")
            if params.get("vnp_Amount") != str(order["total"] * 100):
                return reply("04", "Invalid amount")
            seen = conn.execute("SELECT result FROM payment_events WHERE provider='vnpay' AND txn_id=?", (txn,)).fetchone()
            if seen and (seen["result"] != "failed" or not success):
                return reply("02", "Order already confirmed")
            if order["paid"]:
                if success:  # khách trả hai lần: lưu lại để quản trị hoàn tiền
                    _record(conn, "vnpay", txn, oid, order["total"], "duplicate", params)
                return reply("02", "Order already confirmed")
            result = _receive_money(conn, order) if success else "failed"
            _record(conn, "vnpay", txn, oid, order["total"], result, params)
        return reply("00", "Confirm Success")
    except Exception:
        import logging
        logging.getLogger("techshop").exception("Lỗi xử lý IPN VNPAY")
        return reply("99", "Unknown error")


@route("GET", "/api/payments/vnpay/return", auth=None, csrf=False)
def vnpay_return(ctx):
    """Trình duyệt quay về từ VNPAY. Chỉ hiển thị kết quả, trạng thái đơn chỉ đổi qua IPN."""
    params = dict(ctx.query)
    oid = params.get("vnp_TxnRef", "").split("T")[0]
    if not ctx.cfg.card_enabled or not vnpay.verify(ctx.cfg.vnp_hash_secret, params) or not re.fullmatch(r"DH[0-9]{8}", oid):
        return RedirectResponse("/?pay=invalid", status_code=303)
    ok = params.get("vnp_ResponseCode") == "00" and params.get("vnp_TransactionStatus") == "00"
    return RedirectResponse(f"/?pay={'ok' if ok else 'fail'}&order={oid}", status_code=303)


@route("POST", "/api/webhooks/bank", auth=None, csrf=False)
def bank_webhook(ctx):
    """Nhận {"transactionId","amount","content"} từ dịch vụ theo dõi tài khoản ngân hàng."""
    secret = ctx.cfg.bank_webhook_secret
    if not secret:
        raise ApiError(404, "Không tìm thấy.")
    given = ctx.headers.get("authorization", "")
    if not hmac.compare_digest(given.encode(), f"Bearer {secret}".encode()):
        raise ApiError(401, "Sai khóa xác thực.")
    txn = v.text(ctx.body, "transactionId", 100)
    content = v.text(ctx.body, "content", 500)
    amount = v.integer(ctx.body, "amount", 1, 10**13, "Số tiền không hợp lệ.")
    if not txn:
        raise ApiError(400, "Thiếu mã giao dịch.")
    match = re.search(r"DH[\s\-]?([0-9]{8})(?![0-9])", content, re.I)
    oid = "DH" + match.group(1) if match else ""
    services.expire_orders(ctx.db)
    with ctx.db.tx() as conn:
        seen = conn.execute("SELECT result FROM payment_events WHERE provider='bank' AND txn_id=?", (txn,)).fetchone()
        if seen:
            return dict(result=seen["result"], repeated=True)
        order = conn.execute("SELECT * FROM orders WHERE id=? AND pay_method='bank'", (oid,)).fetchone()
        if not order:
            result = "not_found"
        elif order["paid"]:
            result = "duplicate"
        elif amount != order["total"]:
            result = "amount_mismatch"
        else:
            result = _receive_money(conn, order)
        _record(conn, "bank", txn, order["id"] if order else "", amount, result, ctx.body)
    return dict(result=result)


# ---------- Chỉ dùng ở chế độ thử (DEMO_MODE) ----------
def _demo_order(conn, ctx):
    if not ctx.cfg.demo:
        raise ApiError(404, "Không tìm thấy.")
    order = conn.execute("SELECT * FROM orders WHERE id=?", (ctx.params["oid"],)).fetchone()
    if not order or (order["user_id"] != ctx.user["id"] and not ctx.is_admin):
        raise ApiError(404, "Không tìm thấy đơn hàng.")
    return order


@route("POST", "/api/demo/orders/{oid}/pay")
def demo_pay(ctx):
    services.expire_orders(ctx.db)
    with ctx.db.tx() as conn:
        order = _demo_order(conn, ctx)
        if order["cancelled"] or order["paid"] or order["pay_method"] != "bank":
            raise ApiError(409, "Đơn hàng không chờ chuyển khoản.")
        services.mark_paid(conn, order)
    return {"ok": True}


@route("POST", "/api/demo/orders/{oid}/delivered-ago")
def demo_delivered_ago(ctx):
    with ctx.db.tx() as conn:
        order = _demo_order(conn, ctx)
        days = v.integer(ctx.body, "days", 0, 365)
        if order["status"] != 4 or conn.execute("SELECT 1 FROM returns WHERE order_id=?", (order["id"],)).fetchone():
            raise ApiError(409, "Chỉ áp dụng cho đơn đã giao, chưa yêu cầu đổi trả.")
        log = json.loads(order["status_log"])
        log[4] = clock.now_ms() - days * clock.DAY - 1000
        conn.execute("UPDATE orders SET status_log=? WHERE id=?", (json.dumps(log), order["id"]))
    return {"ok": True}
