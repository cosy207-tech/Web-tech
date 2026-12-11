# TECHSHOP PC — HƯỚNG DẪN NHẬN VÀ CHẠY BẢN HOÀN THIỆN

## 1. Nội dung dự án

TechShop PC là website bán PC, laptop, linh kiện máy tính, màn hình và gaming gear. Công nghệ: Python, Starlette, SQLite, HTML, CSS và JavaScript.

Các phần đã có trong mã nguồn:
- Trang chủ, danh mục, tìm kiếm, bộ lọc, sắp xếp và trang chi tiết sản phẩm.
- Tài khoản, đăng nhập/đăng ký, OTP và quên mật khẩu (tùy cấu hình gửi email/SMS; demo có cơ chế thử nghiệm).
- Giỏ hàng, voucher, tính tiền, phí giao hàng và kiểm tra tồn kho ở backend.
- Đặt hàng, theo dõi trạng thái, lịch sử đơn, xử lý hủy/đổi trả.
- Thanh toán COD, chuyển khoản/VNPAY theo cấu hình; chế độ demo có mô phỏng riêng.
- Đánh giá sản phẩm, đổi trả và yêu cầu bảo hành theo từng sản phẩm trong đơn đã giao.
- Quản trị kho: theo dõi số lượng, ghi lịch sử xuất kho khi bán, nhập lại khi hủy đơn và điều chỉnh tồn kho; xem danh sách hàng sắp hết.
- PC Builder: chọn linh kiện, kiểm tra tương thích cơ bản, lưu cấu hình và đưa cấu hình vào giỏ.

## 2. Cách chạy trên Windows

1. Giải nén ZIP vào thư mục riêng, ví dụ `D:\TechShop_PC`.
2. Mở VS Code → File → Open Folder → chọn thư mục `TechShop_PC` (thư mục có `run.py`).
3. Mở Terminal và kiểm tra Python Launcher: `py --version`.
4. Nhấn `Ctrl + Shift + B`, chọn task `TechShop: Khởi động (tự chuẩn bị môi trường)`.
5. Lần đầu task tạo `.venv`, cài thư viện, tạo `.env` từ `.env.demo` nếu chưa có, khởi tạo dữ liệu PC và chạy máy chủ.
6. Mở `http://127.0.0.1:8000`.
7. Dừng website bằng `Ctrl + C` trong Terminal đang chạy máy chủ.

Nếu VS Code không hiện task, xem `HUONG_DAN_CHAY_VS_CODE.md` để chạy bằng lệnh thủ công.

## 3. Tài khoản demo

| Vai trò | Tên đăng nhập | Mật khẩu |
|---|---|---|
| Khách hàng | `khach` | `123456` |
| Quản trị | `admin` | `admin12345` |

Tài khoản demo chỉ được tạo khi khởi tạo database mới và chế độ demo được bật. Nếu bạn dùng database cũ, tài khoản có thể khác; không chạy lệnh reset/xóa database để cố tạo lại tài khoản.

## 4. Kịch bản kiểm tra nhanh

### Khách hàng
1. Mở trang chủ khi chưa đăng nhập; kiểm tra danh mục PC và linh kiện.
2. Tìm kiếm một sản phẩm, thử lọc theo danh mục/thông số và mở chi tiết.
3. Đăng nhập bằng tài khoản demo.
4. Thêm sản phẩm vào giỏ, thay đổi số lượng, chọn/bỏ chọn sản phẩm.
5. Sang thanh toán, nhập họ tên, số điện thoại, địa chỉ; thử mã giảm giá hợp lệ/không hợp lệ.
6. Chọn COD để tạo đơn thử nghiệm.
7. Vào tài khoản/đơn hàng để theo dõi trạng thái và thử các thao tác được phép.
8. Mở PC Builder, chọn các nhóm linh kiện và xem cảnh báo tương thích.

### Quản trị
1. Đăng xuất khách hàng và đăng nhập tài khoản quản trị.
2. Mở khu vực quản trị.
3. Kiểm tra danh sách sản phẩm, giá, tồn kho và đơn hàng.
4. Thử cập nhật trạng thái đơn theo đúng thứ tự nghiệp vụ.

## 5. Lưu ý về thanh toán và dữ liệu

- COD có thể kiểm thử trong chế độ demo.
- Chuyển khoản/VNPAY chỉ hoạt động theo cấu hình tương ứng. Không đánh dấu giao dịch thật đã thanh toán chỉ vì người dùng bấm nút mô phỏng.
- Không có thông tin merchant thì không thể thu tiền thật qua VNPAY/MoMo. Cần đăng ký tài khoản với nhà cung cấp và điền khóa bí mật trong `.env`.
- Giá, tồn kho và sản phẩm seed là dữ liệu minh họa cho đồ án, không phải báo giá thị trường.
- Không đưa `.env`, mật khẩu SMTP, khóa VNPAY, database khách hàng hoặc dữ liệu cá nhân lên GitHub/chia sẻ công khai.

## 6. Nâng cấp từ dự án TechShop cũ

Nếu đang có database cũ, hãy sao lưu `data/` và `.env` trước. Giữ lại hai phần này khi chuyển mã nguồn. Xem `Huong_dan_nang_cap_TechShop_PC.md` và `UPGRADE_TU_TECHSHOP_CU.md`. Không xóa database cũ và không chạy lệnh khởi tạo lại trên dữ liệu đang dùng nếu chưa sao lưu.

## 7. Kết quả kiểm tra mã nguồn trong lần đóng gói

- `python -m pytest tests -q`: 28 test passed.
- `python -m compileall -q run.py manage.py server`: hoàn tất.
- `node --check public/app.js`: không báo lỗi cú pháp.

Các bài test tự động không thay thế kiểm thử trực tiếp trên máy Windows, trình duyệt, SMTP hoặc tài khoản cổng thanh toán thật.
