"""Tài khoản: đăng ký, đăng nhập, hồ sơ, đổi và đặt lại mật khẩu bằng OTP."""
import hmac
import secrets
import sqlite3

from .. import clock, notify, security, services, validate as v
from ..errors import ApiError
from ..web import route

OTP_TTL = 5 * clock.MINUTE
OTP_COOLDOWN = 30_000
OTP_MAX_TRIES = 5
RESET_TTL = 10 * clock.MINUTE


def profile_of(user) -> dict:
    return dict(name=user["username"], role=user["role"], fullName=user["full_name"], phone=user["phone"],
                email=user["email"], address=user["address"])


@route("GET", "/api/me", auth=None)
def me(ctx):
    if not ctx.user:
        return dict(user=None, notifications=0)
    services.expire_orders(ctx.db)
    with ctx.db.read() as conn:
        return dict(user=profile_of(ctx.user), notifications=services.notification_count(conn, ctx.user["id"]))


def _start_session(ctx, conn, user) -> dict:
    if ctx.token:
        conn.execute("DELETE FROM sessions WHERE token_hash=?", (security.sha256(ctx.token),))
    ctx.new_token = security.create_session(conn, user["id"], ctx.cfg.session_days)
    return dict(user=profile_of(user))


@route("POST", "/api/auth/register", auth=None)
def register(ctx):
    # Không cho phép tạo tài khoản theo luồng cũ không xác minh email.
    raise ApiError(400, "Vui lòng đăng ký và xác thực OTP Gmail để tạo tài khoản.")


@route("POST", "/api/auth/register/send", auth=None)
def register_send(ctx):
    if ctx.cfg.demo:
        raise ApiError(400, "Đang bật chế độ DEMO. Hãy tắt DEMO_MODE để gửi OTP Gmail thật.")
    if not (ctx.cfg.smtp_host and ctx.cfg.smtp_user and ctx.cfg.smtp_password and ctx.cfg.smtp_from):
        raise ApiError(503, "Chưa cấu hình Gmail SMTP đầy đủ. Vui lòng kiểm tra SMTP_HOST, SMTP_USER, SMTP_PASSWORD và SMTP_FROM trong file .env.")

    security.limit(ctx.db, f"register:{ctx.ip}", 5, clock.HOUR)
    b = ctx.body
    username = v.text(b, "username", 40).lower()
    pw, pw2 = v.password(b, "password"), v.password(b, "password2")
    phone = v.norm_phone(v.text(b, "phone", 20))
    email = v.text(b, "email", 120).lower()
    if not v.is_username(username):
        raise ApiError(400, "Tên đăng nhập gồm 3-20 ký tự: chữ không dấu, số, dấu _ hoặc .")
    if not v.is_phone(phone):
        raise ApiError(400, "Số điện thoại chưa hợp lệ (ví dụ: 0901234567).")
    if not v.is_email(email) or not email.endswith("@gmail.com"):
        raise ApiError(400, "Vui lòng nhập địa chỉ Gmail hợp lệ để nhận mã OTP.")
    v.new_password(pw)
    if pw != pw2:
        raise ApiError(400, "Hai mật khẩu chưa khớp. Vui lòng nhập lại.")

    code = f"{secrets.randbelow(10**6):06d}"
    now = clock.now_ms()
    with ctx.db.tx() as conn:
        if conn.execute("SELECT 1 FROM users WHERE username=? OR phone=? OR email=?",
                        (username, phone, email)).fetchone():
            raise ApiError(409, "Tên đăng nhập, số điện thoại hoặc Gmail đã được sử dụng.")
        pending = conn.execute("SELECT * FROM pending_registrations WHERE username=? OR phone=? OR email=?",
                               (username, phone, email)).fetchone()
        if pending and pending["username"] != username:
            raise ApiError(409, "Gmail hoặc số điện thoại đang được dùng cho một yêu cầu đăng ký khác.")
        if pending and now - pending["sent_at"] < OTP_COOLDOWN:
            wait = -(-(OTP_COOLDOWN - (now - pending["sent_at"])) // 1000)
            raise ApiError(429, f"Vui lòng chờ {wait} giây rồi gửi lại mã.")
        conn.execute("DELETE FROM pending_registrations WHERE expires_at<?", (now,))
        conn.execute(
            "INSERT INTO pending_registrations(username,pw_hash,phone,email,code_hash,expires_at,tries,sent_at) "
            "VALUES(?,?,?,?,?,?,0,?) ON CONFLICT(username) DO UPDATE SET "
            "pw_hash=excluded.pw_hash,phone=excluded.phone,email=excluded.email,code_hash=excluded.code_hash,"
            "expires_at=excluded.expires_at,tries=0,sent_at=excluded.sent_at",
            (username, security.hash_password(pw), phone, email,
             security.keyed_hash(ctx.cfg.secret_key, f"register:{email}:{code}"),
             now + OTP_TTL, now))
    try:
        # Gửi đồng bộ để API chỉ xác nhận thành công khi Gmail SMTP nhận thư.
        notify.send_email(ctx.cfg, email, code)
    except Exception:
        with ctx.db.tx() as conn:
            conn.execute("DELETE FROM pending_registrations WHERE email=?", (email,))
        raise ApiError(503, "Không thể gửi OTP. Vui lòng kiểm tra cấu hình Gmail SMTP và thử lại.")
    return dict(ok=True, masked=email[0] + "***@" + email.split("@", 1)[1],
                expiresIn=OTP_TTL // 1000, resendIn=OTP_COOLDOWN // 1000)


@route("POST", "/api/auth/register/verify", auth=None)
def register_verify(ctx):
    username = v.text(ctx.body, "username", 40).lower()
    email = v.text(ctx.body, "email", 120).lower()
    code = v.text(ctx.body, "code", 10)
    if not (len(code) == 6 and code.isascii() and code.isdigit()):
        raise ApiError(400, "Vui lòng nhập đủ 6 số OTP.")
    security.limit(ctx.db, f"registerverify:{ctx.ip}", 30, 15 * clock.MINUTE)
    now = clock.now_ms()
    error = None
    result = None
    with ctx.db.tx() as conn:
        row = conn.execute("SELECT * FROM pending_registrations WHERE username=? AND email=?",
                           (username, email)).fetchone()
        if not row or now > row["expires_at"]:
            error = "Mã OTP không đúng hoặc đã hết hạn. Vui lòng đăng ký/gửi mã lại."
        elif row["tries"] >= OTP_MAX_TRIES:
            error = "Bạn đã nhập sai quá 5 lần. Vui lòng yêu cầu mã mới."
        else:
            expected = security.keyed_hash(ctx.cfg.secret_key, f"register:{email}:{code}")
            if not hmac.compare_digest(row["code_hash"], expected):
                tries = row["tries"] + 1
                conn.execute("UPDATE pending_registrations SET tries=? WHERE username=?", (tries, username))
                left = OTP_MAX_TRIES - tries
                error = "Mã OTP chưa đúng. " + (f"Bạn còn {left} lần thử." if left else "Vui lòng gửi mã mới.")
            else:
                try:
                    cur = conn.execute(
                        "INSERT INTO users(username,pw_hash,role,phone,email,created_at) VALUES(?,?,'customer',?,?,?)",
                        (row["username"], row["pw_hash"], row["phone"], row["email"], now))
                except sqlite3.IntegrityError:
                    error = "Tên đăng nhập, số điện thoại hoặc Gmail đã được sử dụng."
                else:
                    user = conn.execute("SELECT * FROM users WHERE id=?", (cur.lastrowid,)).fetchone()
                    conn.execute("DELETE FROM pending_registrations WHERE username=?", (username,))
                    result = _start_session(ctx, conn, user)
    if error:
        raise ApiError(400, error)
    return result


@route("POST", "/api/auth/login", auth=None)
def login(ctx):
    username = v.text(ctx.body, "username", 40).lower()
    pw = v.password(ctx.body, "password")
    if not username or not pw:
        raise ApiError(400, "Vui lòng nhập tên đăng nhập và mật khẩu.")
    limits = [(f"login:{ctx.ip}:{username}", 10), (f"loginip:{ctx.ip}", 50), (f"loginuser:{username}", 100)]
    # Kiểm tra và ghi lượt trước khi so mật khẩu để các yêu cầu song song không vượt ngưỡng.
    with ctx.db.tx() as conn:
        if any(security.count_hits(conn, k, 15 * clock.MINUTE) >= m for k, m in limits):
            raise ApiError(429, "Bạn đã nhập sai quá nhiều lần. Vui lòng thử lại sau 15 phút.")
        for key, _ in limits:
            security.add_hit(conn, key)
        user = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    ok = bool(user) and security.verify_password(pw, user["pw_hash"])
    if not user:
        raise ApiError(404, "Tài khoản chưa tồn tại. Hãy bấm \"Đăng ký ngay\" bên dưới.")
    if not ok:
        raise ApiError(401, "Sai mật khẩu. Vui lòng nhập lại.", wrongPassword=True)
    with ctx.db.tx() as conn:
        conn.execute("DELETE FROM rate_limits WHERE key=?", (limits[0][0],))
        for key, _ in limits[1:]:  # đăng nhập đúng không tính vào ngưỡng chung
            conn.execute("DELETE FROM rate_limits WHERE rowid=(SELECT MAX(rowid) FROM rate_limits WHERE key=?)", (key,))
        return _start_session(ctx, conn, user)


@route("POST", "/api/auth/logout", auth=None)
def logout(ctx):
    if ctx.token:
        with ctx.db.tx() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash=?", (security.sha256(ctx.token),))
    ctx.new_token = ""
    return {"ok": True}


@route("PUT", "/api/me/profile")
def update_profile(ctx):
    b = ctx.body
    name = v.text(b, "fullName", 100)
    phone = v.norm_phone(v.text(b, "phone", 20))
    email = v.text(b, "email", 120).lower()
    address = v.text(b, "address", 250)
    if len(name) < 2:
        raise ApiError(400, "Vui lòng nhập họ tên (tối thiểu 2 ký tự).")
    if not ctx.is_admin and (not phone or not email):
        raise ApiError(400, "Số điện thoại và Email là bắt buộc để nhận mã OTP khi quên mật khẩu.")
    if phone and not v.is_phone(phone):
        raise ApiError(400, "Số điện thoại chưa hợp lệ (ví dụ: 0901234567).")
    if email and not v.is_email(email):
        raise ApiError(400, "Email chưa hợp lệ.")
    uid = ctx.user["id"]
    with ctx.db.tx() as conn:
        if phone and conn.execute("SELECT 1 FROM users WHERE phone=? AND id<>?", (phone, uid)).fetchone():
            raise ApiError(409, "Số điện thoại này đã được dùng cho tài khoản khác.")
        if email and conn.execute("SELECT 1 FROM users WHERE email=? AND id<>?", (email, uid)).fetchone():
            raise ApiError(409, "Email này đã được dùng cho tài khoản khác.")
        conn.execute("UPDATE users SET full_name=?, phone=?, email=?, address=? WHERE id=?", (name, phone, email, address, uid))
        # Đổi liên hệ thì mã OTP đã gửi tới liên hệ cũ hết hiệu lực.
        conn.execute("DELETE FROM otps WHERE user_id=?", (uid,))
        return dict(user=profile_of(conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()))


@route("POST", "/api/me/password")
def change_password(ctx):
    b = ctx.body
    old, new, new2 = (v.password(b, k) for k in ("oldPassword", "password", "password2"))
    if not old or not new or not new2:
        raise ApiError(400, "Vui lòng nhập đủ mật khẩu hiện tại, mật khẩu mới và nhập lại.")
    security.limit(ctx.db, f"pwchange:{ctx.user['id']}", 10, 15 * clock.MINUTE)
    if not security.verify_password(old, ctx.user["pw_hash"]):
        raise ApiError(400, "Mật khẩu hiện tại chưa đúng.")
    v.new_password(new, ctx.user["role"], "Mật khẩu mới")
    if new == old:
        raise ApiError(400, "Mật khẩu mới phải khác mật khẩu hiện tại.")
    if new != new2:
        raise ApiError(400, "Hai mật khẩu mới chưa khớp.")
    hashed = security.hash_password(new)
    with ctx.db.tx() as conn:
        conn.execute("UPDATE users SET pw_hash=? WHERE id=?", (hashed, ctx.user["id"]))
        conn.execute("DELETE FROM sessions WHERE user_id=? AND token_hash<>?", (ctx.user["id"], security.sha256(ctx.token)))
    return {"ok": True}


# ---------- Quên mật khẩu ----------
def _destination(ctx) -> tuple[str, str]:
    channel = v.text(ctx.body, "channel", 10)
    if channel not in ("phone", "mail"):
        raise ApiError(400, "Dữ liệu gửi lên không hợp lệ.")
    if channel not in ctx.cfg.otp_channels:
        raise ApiError(400, "Kênh nhận mã này hiện chưa được hỗ trợ. Vui lòng chọn cách khác.")
    contact = v.text(ctx.body, "contact", 120)
    if not contact:
        raise ApiError(400, f"Vui lòng nhập {'số điện thoại' if channel == 'phone' else 'Gmail'} đã đăng ký.")
    if channel == "phone":
        contact = v.norm_phone(contact)
        if not v.is_phone(contact):
            raise ApiError(400, "Số điện thoại chưa hợp lệ (ví dụ: 0901234567).")
    else:
        contact = contact.lower()
        if not v.is_email(contact):
            raise ApiError(400, "Gmail chưa hợp lệ (ví dụ: ten@gmail.com).")
    return channel, contact


@route("POST", "/api/auth/forgot/send", auth=None)
def forgot_send(ctx):
    channel, dest = _destination(ctx)
    security.limit(ctx.db, f"otpip:{ctx.ip}", 20, clock.HOUR)
    code = f"{secrets.randbelow(10**6):06d}"
    with ctx.db.tx() as conn:
        now = clock.now_ms()
        row = conn.execute("SELECT sent_at FROM otps WHERE dest=?", (dest,)).fetchone()
        if row and now - row["sent_at"] < OTP_COOLDOWN:
            wait = -(-(OTP_COOLDOWN - (now - row["sent_at"])) // 1000)
            raise ApiError(429, f"Vui lòng chờ {wait} giây rồi gửi lại mã.")
        if security.count_hits(conn, f"otpdest:{dest}", clock.HOUR) >= 5:
            raise ApiError(429, "Bạn đã yêu cầu mã quá nhiều lần. Vui lòng thử lại sau 1 giờ.")
        security.add_hit(conn, f"otpdest:{dest}")
        column = "phone" if channel == "phone" else "email"
        user = conn.execute(f"SELECT id FROM users WHERE {column}=?", (dest,)).fetchone()
        conn.execute("INSERT OR REPLACE INTO otps(dest,user_id,code_hash,expires_at,tries,sent_at) VALUES(?,?,?,?,0,?)",
                     (dest, user["id"] if user else None, security.keyed_hash(ctx.cfg.secret_key, f"{dest}:{code}"),
                      now + OTP_TTL, now))
    masked = "******" + dest[-3:] if channel == "phone" else dest[0] + "***@" + dest.split("@")[1]
    out = dict(masked=masked, resendIn=OTP_COOLDOWN // 1000)
    if ctx.cfg.demo:
        out["demoOtp"] = code if user else ""
    elif user:
        notify.deliver_otp(ctx.cfg, channel, dest, code)
    return out


@route("POST", "/api/auth/forgot/verify", auth=None)
def forgot_verify(ctx):
    _, dest = _destination(ctx)
    code = v.text(ctx.body, "code", 10)
    if not (len(code) == 6 and code.isascii() and code.isdigit()):
        raise ApiError(400, "Vui lòng nhập đủ 6 số.")
    security.limit(ctx.db, f"otpverify:{ctx.ip}", 30, 15 * clock.MINUTE)
    expired = "Mã OTP không đúng hoặc đã hết hạn. Hãy bấm gửi lại mã."
    locked = "Bạn đã nhập sai quá 5 lần. Vui lòng gửi lại mã mới."
    token = error = None
    with ctx.db.tx() as conn:
        row = conn.execute("SELECT * FROM otps WHERE dest=?", (dest,)).fetchone()
        if not row or not row["code_hash"] or clock.now_ms() > row["expires_at"]:
            error = expired
        elif row["tries"] >= OTP_MAX_TRIES:
            error = locked
        elif row["user_id"] is None or not hmac.compare_digest(
                row["code_hash"], security.keyed_hash(ctx.cfg.secret_key, f"{dest}:{code}")):
            tries = row["tries"] + 1
            conn.execute("UPDATE otps SET tries=? WHERE dest=?", (tries, dest))
            error = locked if tries >= OTP_MAX_TRIES else f"Mã OTP chưa đúng. Bạn còn {OTP_MAX_TRIES - tries} lần thử."
        else:
            token = secrets.token_urlsafe(32)
            conn.execute("UPDATE otps SET code_hash='', reset_hash=?, reset_expires=? WHERE dest=?",
                         (security.sha256(token), clock.now_ms() + RESET_TTL, dest))
    if error:
        raise ApiError(400, error)
    return dict(resetToken=token)


@route("POST", "/api/auth/forgot/reset", auth=None)
def forgot_reset(ctx):
    _, dest = _destination(ctx)
    token = v.text(ctx.body, "resetToken", 100)
    new, new2 = v.password(ctx.body, "password"), v.password(ctx.body, "password2")
    gone = ApiError(400, "Phiên xác nhận đã hết hạn. Vui lòng thực hiện lại từ đầu.")

    def pending(conn):
        row = conn.execute("SELECT o.reset_hash, o.reset_expires, u.id, u.username, u.role FROM otps o "
                           "JOIN users u ON u.id=o.user_id WHERE o.dest=?", (dest,)).fetchone()
        if not token or not row or not row["reset_hash"] or clock.now_ms() > row["reset_expires"] \
                or not hmac.compare_digest(row["reset_hash"], security.sha256(token)):
            raise gone
        return row

    with ctx.db.read() as conn:
        row = pending(conn)
    v.new_password(new, row["role"], "Mật khẩu mới")
    if new != new2:
        raise ApiError(400, "Hai mật khẩu mới chưa khớp.")
    hashed = security.hash_password(new)
    with ctx.db.tx() as conn:
        row = pending(conn)
        conn.execute("UPDATE users SET pw_hash=? WHERE id=?", (hashed, row["id"]))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))
        conn.execute("DELETE FROM otps WHERE user_id=?", (row["id"],))
        conn.execute("DELETE FROM rate_limits WHERE key=?", (f"loginuser:{row['username']}",))
    return dict(username=row["username"])
