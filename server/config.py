"""Cấu hình đọc từ biến môi trường (và file .env nếu có)."""
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


class ConfigError(RuntimeError):
    pass


class Config:
    def __init__(self, env: dict | None = None):
        e = os.environ if env is None else env
        get = lambda k, d="": str(e.get(k, d)).strip()
        flag = lambda k, d="0": get(k, d).lower() in ("1", "true", "yes", "on")

        self.env = get("APP_ENV", "production").lower()
        self.production = self.env != "development"
        self.demo = flag("DEMO_MODE")
        self.host = get("HOST", "127.0.0.1")
        self.port = int(get("PORT", "8000"))
        self.public_url = get("PUBLIC_URL", f"http://localhost:{self.port}").rstrip("/")
        self.forwarded_allow_ips = get("FORWARDED_ALLOW_IPS", "127.0.0.1")
        self.data_dir = Path(get("DATA_DIR") or ROOT / "data").resolve()
        self.db_path = self.data_dir / "techshop.db"
        self.upload_dir = self.data_dir / "uploads"
        self.cookie_secure = flag("COOKIE_SECURE", "1" if self.production else "0")
        self.session_days = int(get("SESSION_DAYS", "7"))
        self.secret_key = get("SECRET_KEY")

        self.bank_name = get("BANK_NAME")
        self.bank_account = get("BANK_ACCOUNT")
        self.bank_holder = get("BANK_HOLDER")
        self.bank_webhook_secret = get("BANK_WEBHOOK_SECRET")

        self.vnp_tmn_code = get("VNP_TMN_CODE")
        self.vnp_hash_secret = get("VNP_HASH_SECRET")
        self.vnp_pay_url = get("VNP_PAY_URL", "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html")

        self.smtp_host = get("SMTP_HOST")
        self.smtp_port = int(get("SMTP_PORT", "587"))
        self.smtp_user = get("SMTP_USER")
        self.smtp_password = get("SMTP_PASSWORD")
        self.smtp_from = get("SMTP_FROM") or self.smtp_user
        self.smtp_ssl = flag("SMTP_SSL")
        self.sms_api_url = get("SMS_API_URL")
        self.sms_api_token = get("SMS_API_TOKEN")

        self.hotline_sales = get("HOTLINE_SALES")
        self.hotline_warranty = get("HOTLINE_WARRANTY")
        self.return_address = get("RETURN_ADDRESS")

        if self.demo:
            if self.production:
                raise ConfigError("DEMO_MODE chỉ được bật khi APP_ENV=development.")
            self.bank_name = self.bank_name or "Vietcombank (demo)"
            self.bank_account = self.bank_account or "0123456789"
            self.bank_holder = self.bank_holder or "CONG TY TNHH TECHSHOP"
            self.return_address = self.return_address or "Kho đổi trả TechShop (địa chỉ mẫu)"

        if self.production:
            if len(self.secret_key) < 32:
                raise ConfigError("Thiếu SECRET_KEY (tối thiểu 32 ký tự). Tạo bằng: python manage.py secret")
            if not self.public_url.startswith("https://"):
                raise ConfigError("PUBLIC_URL phải là địa chỉ https:// khi chạy chính thức.")
            if not self.cookie_secure:
                raise ConfigError("COOKIE_SECURE phải bật khi chạy chính thức.")
            if not self.return_address:
                raise ConfigError("Thiếu RETURN_ADDRESS (địa chỉ kho nhận hàng đổi trả).")
        elif not self.secret_key:
            self.secret_key = secrets.token_hex(32)

    @property
    def bank_enabled(self) -> bool:
        return bool(self.bank_name and self.bank_account and self.bank_holder)

    @property
    def card_enabled(self) -> bool:
        return bool(self.vnp_tmn_code and self.vnp_hash_secret)

    @property
    def otp_channels(self) -> list[str]:
        channels = []
        if self.demo or self.sms_api_url:
            channels.append("phone")
        if self.demo or self.smtp_host:
            channels.append("mail")
        return channels

    def warnings(self) -> list[str]:
        out = []
        if not self.bank_enabled:
            out.append("Chưa cấu hình tài khoản ngân hàng: phương thức chuyển khoản bị ẩn.")
        if not self.card_enabled:
            out.append("Chưa cấu hình VNPAY: phương thức thanh toán thẻ bị ẩn.")
        if "phone" not in self.otp_channels:
            out.append("Chưa cấu hình SMS_API_URL: không gửi được OTP qua số điện thoại.")
        elif self.sms_api_url and not self.sms_api_token:
            out.append("Đã khai báo SMS_API_URL nhưng thiếu SMS_API_TOKEN; nhà cung cấp có thể từ chối gửi OTP.")
        if "mail" not in self.otp_channels:
            out.append("Chưa cấu hình SMTP: không gửi được OTP qua email.")
        elif self.smtp_host and (not self.smtp_user or not self.smtp_password):
            out.append("Đã khai báo SMTP nhưng thiếu SMTP_USER hoặc SMTP_PASSWORD. Với Gmail, hãy dùng Mật khẩu ứng dụng.")
        return out
