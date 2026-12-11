# Chạy thật: tài khoản, OTP email, quên mật khẩu

## Tài khoản khách lưu ở đâu?
Trong file SQLite `data/techshop.db` (bảng `users`; mật khẩu đã băm bằng scrypt, không lưu mật khẩu gốc).
Đơn hàng, giỏ hàng, phiên đăng nhập cũng nằm trong file này. **Sao lưu thư mục `data/` mỗi ngày.**
Đăng ký đang chờ xác thực OTP nằm tạm ở bảng `signups` (tự xóa sau khi xác thực hoặc quá hạn).

## Bước 1: tạo Mật khẩu ứng dụng Gmail (để gửi OTP)
1. Dùng một Gmail riêng của shop, bật **Xác minh 2 bước**.
2. Vào https://myaccount.google.com/apppasswords, tạo mật khẩu ứng dụng (16 ký tự).
3. Gmail miễn phí gửi được khoảng vài trăm email mỗi ngày. Shop đông hơn nên dùng dịch vụ email giao dịch (Resend, Brevo...) với cùng cách điền SMTP.

## Bước 2: điền file `.env` (copy từ `.env.example`)
```
APP_ENV=production
PUBLIC_URL=https://ten-mien-cua-ban.vn
SECRET_KEY=<chạy: python manage.py secret>
RETURN_ADDRESS=<địa chỉ kho nhận hàng đổi trả>
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_SSL=0
SMTP_USER=shop@gmail.com
SMTP_PASSWORD=<mật khẩu ứng dụng 16 ký tự>
SMTP_FROM=shop@gmail.com
SIGNUP_OTP=1
```
Không đặt `DEMO_MODE`. Chế độ thử hiện mã OTP trên màn hình và có nút giả lập thanh toán.
Cần tên miền có HTTPS (xem thư mục `deploy/`: Caddyfile, nginx.conf, Docker).

## Luồng đã có sau khi cập nhật
- **Đăng ký:** nhập thông tin, hệ thống gửi OTP 6 số tới email (chưa tạo tài khoản). Nhập đúng OTP mới tạo tài khoản và đăng nhập.
- **Quên mật khẩu:** chọn Gmail, nhập email đã đăng ký, nhận OTP, đặt mật khẩu mới.
- OTP sống 5 phút, dùng một lần, sai quá 5 lần phải xin mã mới, gửi lại cách nhau 30 giây, tối đa 5 mã mỗi giờ cho mỗi email.

## Kiểm tra trước khi mở bán
1. Chạy `python run.py`, đọc các dòng cảnh báo in ra (nếu còn "CHƯA yêu cầu OTP email" nghĩa là chưa cấu hình xong SMTP).
2. Đăng ký thử bằng email thật của bạn, kiểm tra cả thư mục Spam.
3. Thử quên mật khẩu bằng email đó.
4. Đổi mật khẩu quản trị mặc định (`admin`/`admin12345` chỉ để thử).
