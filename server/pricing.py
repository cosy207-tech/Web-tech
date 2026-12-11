"""Quy tắc giá: ngày sale, mã giảm giá, phí vận chuyển, quà tặng. Máy chủ là nơi tính duy nhất."""
import re
from datetime import datetime, timedelta

FREE_SHIP_FROM = 5_000_000
SHIP_FEE = 30_000


def money(n: int) -> str:
    return f"{n:,}".replace(",", ".") + " ₫"


# Mã ngày thường: không dùng được trong ngày sale
NORMAL_CODES = {
    "GIAM10": dict(type="pct", value=10, cap=2_000_000, min=0, desc="Giảm 10% (tối đa 2.000.000 ₫)"),
    "GIAM500K": dict(type="amt", value=500_000, min=10_000_000, desc="Giảm 500.000 ₫ cho đơn từ 10.000.000 ₫"),
    "SINHVIEN": dict(type="pct", value=5, cap=1_000_000, min=0, desc="Giảm 5% cho sinh viên"),
    "GIAM200K": dict(type="amt", value=200_000, min=3_000_000, desc="Giảm 200.000 ₫ cho đơn từ 3.000.000 ₫"),
    "THANTHIET": dict(type="pct", value=3, cap=600_000, min=0, desc="Giảm 3% khách thân thiết (tối đa 600.000 ₫)"),
}

# Mã ngày sale, mỗi mã một khung 3 giờ: (giờ bắt đầu, mã, loại, giá trị, mức tối đa, đơn tối thiểu)
SLOTS = [
    (0, "SALE0H", "pct", 10, 2_000_000, 0),
    (3, "SALE3H", "pct", 7, 1_500_000, 0),
    (6, "SALE6H", "pct", 5, 1_000_000, 0),
    (9, "SALE9H", "amt", 800_000, 0, 10_000_000),
    (12, "SALE12H", "pct", 12, 3_000_000, 0),
    (15, "SALE15H", "pct", 6, 1_200_000, 0),
    (18, "SALE18H", "amt", 1_000_000, 0, 15_000_000),
    (21, "SALE21H", "pct", 15, 4_000_000, 0),
]


def sale_label(now: datetime) -> str | None:
    parts = []
    if now.day == now.month:
        parts.append(f"Sale ngày đôi {now.day}/{now.month}")
    if now.day == 1:
        parts.append("Sale đầu tháng")
    if now.day == 15:
        parts.append("Sale giữa tháng")
    return " + ".join(parts) or None


def next_sale(now: datetime) -> dict:
    for i in range(1, 63):
        day = now + timedelta(days=i)
        label = sale_label(day)
        if label:
            return dict(date=day.strftime("%d/%m"), label=label, days=i)
    return dict(date="", label="", days=0)


def code_def(code: str) -> dict | None:
    if code in NORMAL_CODES:
        return dict(NORMAL_CODES[code], normal=True)
    for start, name, kind, value, cap, minimum in SLOTS:
        if name == code:
            if kind == "pct":
                desc = f"Giảm {value}% (tối đa {money(cap)})"
            else:
                desc = f"Giảm {money(value)} cho đơn từ {money(minimum)}"
            desc += f" · khung {start}h-{(start + 3) % 24}h"
            return dict(type=kind, value=value, cap=cap, min=minimum, slot=start, desc=desc, normal=False)
    return None


def code_problem(code: str, subtotal: int, now: datetime) -> str | None:
    """None nếu mã dùng được cho đơn này, ngược lại là lý do."""
    c = code_def(code)
    if c is None:
        return "Mã giảm giá không đúng hoặc đã hết hạn."
    on_sale = sale_label(now)
    if c["normal"]:
        if on_sale:
            return "Mã này chỉ dùng vào ngày thường. Hôm nay là ngày sale, hãy dùng mã khung giờ đang diễn ra."
    else:
        if not on_sale:
            return f"Mã này chỉ dùng trong ngày sale (ngày đôi, đầu tháng, giữa tháng). Ngày sale tiếp theo: {next_sale(now)['date']}."
        current = now.hour // 3 * 3
        if c["slot"] > current:
            return f"Chưa đến khung giờ của mã này (mở lúc {c['slot']}h)."
        if c["slot"] < current:
            return f"Mã đã hết hạn khung giờ {c['slot']}h-{(c['slot'] + 3) % 24}h."
    if subtotal < c["min"]:
        return f"Đơn hàng chưa đủ điều kiện: {c['desc']}."
    return None


def discount(code: str, subtotal: int) -> int:
    c = code_def(code)
    if c is None or subtotal < c["min"]:
        return 0
    if c["type"] == "pct":
        return min((subtotal * c["value"] + 50) // 100, c["cap"])
    return min(c["value"], subtotal)


def coupon_list(subtotal: int, now: datetime) -> list[dict]:
    label = sale_label(now)
    if label:
        current = now.hour // 3 * 3
        codes = [s[1] for s in SLOTS if s[0] == current]
    else:
        codes = list(NORMAL_CODES)
    return [dict(code=k, desc=code_def(k)["desc"], eligible=subtotal >= code_def(k)["min"]) for k in codes]


def shipping_fee(subtotal: int, item_count: int) -> int:
    return 0 if not item_count or subtotal >= FREE_SHIP_FROM else SHIP_FEE


# Khuyến mãi quà tặng kèm. gift = mã sản phẩm quà trong danh mục.
PROMOS = [
    dict(gift=122, short="tai nghe", label="Mua 1 bộ PC tặng 1 tai nghe gaming HyperX Cloud Stinger",
         test=lambda category, name: category == "PC"),
    dict(gift=121, short="chuột", label="Mua màn hình gaming tặng 1 chuột Logitech G102",
         test=lambda category, name: category == "Màn hình" and re.search("gaming", name, re.I) is not None),
]


def promo_for(category: str, name: str) -> dict | None:
    return next((p for p in PROMOS if p["test"](category, name)), None)
