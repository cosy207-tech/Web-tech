import pytest

from tests.helpers import Client, Server
from server import notify


def test_registration_requires_gmail_otp(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "send_email", lambda cfg, dest, code: sent.append(("mail", dest, code)))
    srv = Server(SMTP_USER="shop@gmail.com", SMTP_PASSWORD="app-password", SMTP_FROM="shop@gmail.com")
    try:
        c = Client(srv)
        data = dict(username="newcustomer", phone="0905555555", email="newcustomer@gmail.com",
                    password="secret1", password2="secret1")
        # Tài khoản chưa được tạo sau khi chỉ gửi OTP.
        c.post("/api/auth/register/send", data)
        assert c.get("/api/me")["user"] is None
        with srv.db.read() as conn:
            assert conn.execute("SELECT 1 FROM users WHERE username='newcustomer'").fetchone() is None
        assert sent == [("mail", "newcustomer@gmail.com", sent[0][2])]
        c.post("/api/auth/register/verify",
               dict(username="newcustomer", email="newcustomer@gmail.com", code="000000"), status=400)
        c.post("/api/auth/register/verify",
               dict(username="newcustomer", email="newcustomer@gmail.com", code=sent[0][2]))
        assert c.get("/api/me")["user"]["name"] == "newcustomer"
        # OTP chỉ dùng được một lần.
        c.post("/api/auth/register/verify",
               dict(username="newcustomer", email="newcustomer@gmail.com", code=sent[0][2]), status=400)
    finally:
        srv.stop()


def test_registration_reports_gmail_delivery_failure(monkeypatch):
    def fail_send_email(cfg, dest, code):
        raise RuntimeError("SMTP authentication failed")

    monkeypatch.setattr(notify, "send_email", fail_send_email)
    srv = Server()
    try:
        c = Client(srv)
        data = dict(username="mailfailure", phone="0905555556", email="mailfailure@gmail.com",
                    password="secret1", password2="secret1")
        result = c.post("/api/auth/register/send", data, status=503)
        assert "Gmail SMTP" in result["error"]
        assert srv.one("SELECT COUNT(*) FROM pending_registrations WHERE username='mailfailure'") == 0
    finally:
        srv.stop()
