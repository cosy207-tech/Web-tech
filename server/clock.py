"""Thời gian của hệ thống. Mọi nghiệp vụ lấy giờ qua đây (giờ Việt Nam, UTC+7)."""
import time
from datetime import datetime, timezone, timedelta

VN = timezone(timedelta(hours=7))
MINUTE = 60_000
HOUR = 60 * MINUTE
DAY = 24 * HOUR


def now_ms() -> int:
    return int(time.time() * 1000)


def vn(ms: int | None = None) -> datetime:
    return datetime.fromtimestamp((now_ms() if ms is None else ms) / 1000, VN)


def ymd(ms: int) -> str:
    return vn(ms).strftime("%Y-%m-%d")


def dm(ms: int) -> str:
    return vn(ms).strftime("%d/%m")


def dmy(ms: int) -> str:
    return vn(ms).strftime("%d/%m/%Y")
