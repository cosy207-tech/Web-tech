"""Gửi mã OTP qua email (SMTP) hoặc SMS (API HTTP của nhà cung cấp)."""
import json
import logging
import smtplib
import ssl
import threading
import urllib.request
from email.message import EmailMessage

log = logging.getLogger("techshop.notify")


def send_email(cfg, to: str, code: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = "Mã xác thực OTP TechShop"
    msg["From"] = cfg.smtp_from
    msg["To"] = to
    msg.set_content(f"Mã OTP TechShop của bạn là {code}. Mã hết hạn sau 5 phút. Không chia sẻ mã này cho bất kỳ ai.")
    context = ssl.create_default_context()
    if cfg.smtp_ssl:
        server = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=20, context=context)
    else:
        server = smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=20)
    with server:
        if not cfg.smtp_ssl:
            server.starttls(context=context)
        if cfg.smtp_user:
            server.login(cfg.smtp_user, cfg.smtp_password)
        server.send_message(msg)


def send_sms(cfg, to: str, code: str) -> None:
    """Gửi POST JSON {"to","message"}. Đổi hàm này theo tài liệu của nhà cung cấp SMS bạn chọn."""
    body = json.dumps({"to": to, "message": f"TechShop: Ma OTP cua ban la {code}. Het han sau 5 phut. Khong chia se ma nay cho ai."}).encode()
    request = urllib.request.Request(cfg.sms_api_url, data=body, method="POST", headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {cfg.sms_api_token}"})
    with urllib.request.urlopen(request, timeout=20) as response:
        response.read()


def deliver_otp(cfg, channel: str, dest: str, code: str) -> None:
    """Gửi ở luồng nền để thời gian phản hồi không làm lộ tài khoản có tồn tại hay không."""
    def run():
        try:
            (send_sms if channel == "phone" else send_email)(cfg, dest, code)
        except Exception:
            log.exception("Không gửi được OTP qua %s", channel)

    threading.Thread(target=run, daemon=True).start()
