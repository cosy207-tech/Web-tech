"""Nhận ảnh dạng data URL, kiểm tra và mã hóa lại thành JPEG sạch."""
import base64
import binascii
import io
import secrets
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .errors import ApiError

MAX_BYTES = 900 * 1024
MAX_PIXELS = 16_000_000


def decode_image(data_url) -> bytes:
    bad = ApiError(400, "Hình ảnh không hợp lệ. Chỉ nhận ảnh JPG, PNG hoặc WEBP dưới 900 KB.")
    if not isinstance(data_url, str) or not data_url.startswith("data:image/") or ";base64," not in data_url[:64]:
        raise bad
    payload = data_url.split(";base64,", 1)[1]
    if len(payload) > MAX_BYTES * 4 // 3 + 4:
        raise bad
    try:
        raw = base64.b64decode(payload, validate=True)
        with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > MAX_PIXELS:
                raise bad
            image = ImageOps.exif_transpose(image).convert("RGBA")
            image.thumbnail((1200, 1200))
            canvas = Image.new("RGB", image.size, "white")
            canvas.paste(image, mask=image.getchannel("A"))
            out = io.BytesIO()
            canvas.save(out, "JPEG", quality=85)
            return out.getvalue()
    except (binascii.Error, ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise bad from None


def save(directory: Path, data: bytes) -> str:
    directory.mkdir(parents=True, exist_ok=True)
    name = secrets.token_hex(16) + ".jpg"
    (directory / name).write_bytes(data)
    return name
