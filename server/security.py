"""Mật khẩu, phiên đăng nhập, giới hạn tần suất."""
import base64
import hashlib
import hmac
import secrets

from . import clock
from .errors import ApiError

_N, _R, _P = 2**14, 8, 1


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, _N, _R, _P)
    b64 = lambda b: base64.b64encode(b).decode()
    return f"scrypt${_N}${_R}${_P}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        got = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
        return hmac.compare_digest(got, base64.b64decode(digest))
    except (ValueError, TypeError):
        return False


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def keyed_hash(key: str, value: str) -> str:
    return hmac.new(key.encode(), value.encode(), hashlib.sha256).hexdigest()


def create_session(conn, user_id: int, days: int) -> str:
    token = secrets.token_urlsafe(32)
    now = clock.now_ms()
    conn.execute("INSERT INTO sessions VALUES(?,?,?,?)", (sha256(token), user_id, now, now + days * clock.DAY))
    return token


def session_user(conn, token: str):
    if not token:
        return None
    return conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?",
        (sha256(token), clock.now_ms()),
    ).fetchone()


def count_hits(conn, key: str, window_ms: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM rate_limits WHERE key=? AND ts>?", (key, clock.now_ms() - window_ms)
    ).fetchone()[0]


def add_hit(conn, key: str) -> None:
    conn.execute("INSERT INTO rate_limits VALUES(?,?)", (key, clock.now_ms()))


def limit(db, key: str, maximum: int, window_ms: int) -> None:
    """Ghi nhận một lượt và chặn nếu vượt ngưỡng (giao dịch riêng nên không bị hoàn tác)."""
    with db.tx() as conn:
        if count_hits(conn, key, window_ms) >= maximum:
            raise ApiError(429, "Bạn thao tác quá nhiều lần. Vui lòng thử lại sau ít phút.")
        add_hit(conn, key)
