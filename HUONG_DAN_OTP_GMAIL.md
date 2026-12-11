# Bật xác thực Gmail OTP khi đăng ký TechShop

## 1. Chuẩn bị Gmail
1. Dùng Gmail của cửa hàng để gửi mã OTP.
2. Bật Xác minh 2 bước cho tài khoản Google.
3. Tạo Mật khẩu ứng dụng (App Password) trong phần Bảo mật tài khoản Google.
4. Sao chép mật khẩu ứng dụng 16 ký tự; không dùng mật khẩu Gmail thông thường.

## 2. Cấu hình file `.env`
Mở file `.env` ở thư mục gốc TechShop. Giữ nguyên các cấu hình khác, chỉ chỉnh/thêm:

```env
APP_ENV=development
DEMO_MODE=0
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_SSL=0
SMTP_USER=your-shop@gmail.com
SMTP_PASSWORD=your-16-character-app-password
SMTP_FROM=your-shop@gmail.com
```

Thay hai giá trị `your-shop@gmail.com` bằng Gmail gửi OTP của cửa hàng và nhập App Password không có khoảng trắng. Không chia sẻ file `.env` hoặc App Password.

## 3. Chạy lại TechShop
Tắt máy chủ đang chạy bằng `Ctrl+C`, sau đó chạy lại:

```bash
python run.py
```

Đăng ký bằng một Gmail khác mà bạn có thể mở hộp thư. Kiểm tra cả thư Spam/Thư rác nếu chưa thấy mã. Mã OTP hết hạn sau 5 phút; hệ thống giới hạn 5 lần nhập sai và yêu cầu chờ 30 giây trước khi gửi lại.

## 4. Lưu ý
- `DEMO_MODE=1` sẽ không cho phép đăng ký OTP Gmail thật. Phải đặt `DEMO_MODE=0`.
- Cấu hình Gmail chỉ là cấu hình gửi email; không dùng mật khẩu Gmail thường.
- Không đưa `.env` lên GitHub hoặc gửi cho người khác.
- Đây là xác thực email đăng ký. Luồng quên mật khẩu hiện tại vẫn giữ riêng.
- Trước khi đưa website lên hosting, cần cấu hình `APP_ENV=production`, HTTPS và các thông số bảo mật theo `.env.example`.
