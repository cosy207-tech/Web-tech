"""Đọc và kiểm tra dữ liệu đầu vào. Thông báo lỗi giống giao diện."""
import re

from .errors import ApiError


def text(body: dict, key: str, maximum: int = 200, strip: bool = True) -> str:
    value = body.get(key, "")
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ApiError(400, "Dữ liệu gửi lên không hợp lệ.")
    if strip:
        value = value.strip()
    if len(value) > maximum:
        raise ApiError(400, f"Nội dung quá dài (tối đa {maximum} ký tự).")
    if "\x00" in value:
        raise ApiError(400, "Dữ liệu gửi lên không hợp lệ.")
    return value


def integer(body: dict, key: str, minimum: int, maximum: int, message: str = "Số không hợp lệ.") -> int:
    value = body.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ApiError(400, message)
    return value


def norm_phone(value: str) -> str:
    return re.sub(r"[\s.\-]", "", value)


def is_phone(value: str) -> bool:
    return re.fullmatch(r"0[0-9]{9}", value) is not None


def is_email(value: str) -> bool:
    return len(value) <= 120 and re.fullmatch(r"[^\s@<>,;\"]+@[^\s@<>,;\"]+\.[^\s@<>,;\"]{2,}", value) is not None


def is_username(value: str) -> bool:
    return re.fullmatch(r"[a-z0-9_.]{3,20}", value) is not None


def password(body: dict, key: str) -> str:
    value = text(body, key, 128, strip=False)
    return value


def new_password(value: str, role: str = "customer", label: str = "Mật khẩu") -> None:
    minimum = 10 if role == "admin" else 6
    if len(value) < minimum:
        raise ApiError(400, f"{label} cần tối thiểu {minimum} ký tự.")


def delivery(body: dict) -> tuple[str, str, str]:
    """Họ tên, số điện thoại, địa chỉ nhận hàng."""
    name = text(body, "name", 100)
    phone = text(body, "phone", 20)
    address = text(body, "address", 250)
    if not name or not phone or not address:
        raise ApiError(400, "Vui lòng nhập đủ họ tên, số điện thoại và địa chỉ.")
    if len(address) < 8:
        raise ApiError(400, "Địa chỉ giao hàng chưa đầy đủ (tối thiểu 8 ký tự).")
    phone = norm_phone(phone)
    if not is_phone(phone):
        raise ApiError(400, "Số điện thoại chưa hợp lệ (ví dụ: 0901234567).")
    return name, phone, address
