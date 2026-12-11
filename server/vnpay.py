"""Cổng thanh toán VNPAY (PAY 2.1.0)."""
import hashlib
import hmac
import secrets
from urllib.parse import quote_plus

from . import clock, services
from .errors import ApiError

LINK_TTL = 15 * clock.MINUTE


def _encode(params: dict) -> str:
    return "&".join(f"{quote_plus(k)}={quote_plus(str(v))}" for k, v in sorted(params.items()) if v not in ("", None))


def sign(secret: str, params: dict) -> str:
    return hmac.new(secret.encode(), _encode(params).encode(), hashlib.sha512).hexdigest()


def verify(secret: str, params: dict) -> bool:
    data = {k: v for k, v in params.items() if k.startswith("vnp_") and k not in ("vnp_SecureHash", "vnp_SecureHashType")}
    given = params.get("vnp_SecureHash", "").lower()
    return given.isascii() and hmac.compare_digest(sign(secret, data), given)


def payment_url(cfg, order, ip: str) -> str:
    now = clock.now_ms()
    expire = min(now + LINK_TTL, order["created_at"] + services.CARD_TTL)
    if expire - now < clock.MINUTE:
        raise ApiError(409, "Đơn đã gần hết hạn thanh toán. Vui lòng đặt lại đơn mới.")
    stamp = lambda ms: clock.vn(ms).strftime("%Y%m%d%H%M%S")
    params = {
        "vnp_Version": "2.1.0", "vnp_Command": "pay", "vnp_TmnCode": cfg.vnp_tmn_code,
        "vnp_Amount": order["total"] * 100, "vnp_CurrCode": "VND",
        "vnp_TxnRef": f"{order['id']}T{secrets.randbelow(10**8):08d}",
        "vnp_OrderInfo": f"Thanh toan don hang {order['id']}", "vnp_OrderType": "other", "vnp_Locale": "vn",
        "vnp_ReturnUrl": f"{cfg.public_url}/api/payments/vnpay/return", "vnp_IpAddr": ip,
        "vnp_CreateDate": stamp(now), "vnp_ExpireDate": stamp(expire),
    }
    return f"{cfg.vnp_pay_url}?{_encode(params)}&vnp_SecureHash={sign(cfg.vnp_hash_secret, params)}"
