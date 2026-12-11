# Cập nhật từ TechShop cũ sang TechShop PC

Tài liệu này dành cho trường hợp bạn đã có `data/techshop.db` và file `.env` trong dự án cũ, muốn chuyển sang phiên bản PC mà không mất tài khoản/đơn hàng.

## 1. Sao lưu trước khi thay mã nguồn

1. Dừng server cũ bằng `Ctrl + C`.
2. Sao chép toàn bộ thư mục `data/` sang một nơi dự phòng.
3. Sao chép file `.env` sang một nơi dự phòng. Không gửi file này cho người khác.

## 2. Giải nén phiên bản mới

1. Giải nén `TechShop_PC_hoan_thien.zip` vào một thư mục mới, ví dụ `Downloads/TechShop_PC`.
2. Mở thư mục mới trong VS Code. Phải thấy trực tiếp `run.py`, `manage.py`, `requirements.txt`, `server/` và `public/`.
3. Chép thư mục `data/` cũ vào thư mục mới. Nếu được hỏi gộp thư mục, chọn gộp; không thay database bằng file mới.
4. Chép file `.env` cũ vào thư mục mới. Không chép `.venv` cũ; môi trường Python được tạo riêng cho thư mục mới.

## 3. Khởi tạo phiên bản PC một lần

1. Trong VS Code, mở đúng thư mục mới chứa `run.py`.
2. Nhấn `Ctrl + Shift + B` và chọn `TechShop: Khởi động (tự chuẩn bị môi trường)`.
3. Task tự tạo `.venv` ở thư mục mới, cài thư viện, giữ nguyên `.env`, chạy `manage.py init` một lần để thêm sản phẩm PC còn thiếu và nạp `product_specs`, rồi mở server.
4. Truy cập `http://127.0.0.1:8000`.

Lần đầu nâng cấp sẽ tạo các bảng schema v2 `product_specs`, `pc_builds`, `pc_build_items`. Các bảng tài khoản, giỏ hàng, đơn hàng, thanh toán, đổi trả và đánh giá cũ không bị xóa. Các sản phẩm mẫu có ID chưa tồn tại (126–140) được thêm; sản phẩm có ID trùng không bị ghi đè giá/tồn kho.

## 4. Những lần sau

Mở đúng thư mục dự án mới trong VS Code rồi nhấn `Ctrl + Shift + B`. Không cần chạy lại `manage.py init` và không cần kích hoạt `Activate.ps1` thủ công.

## 5. Kiểm tra sau khi nâng cấp

- Mở trang chủ khi chưa đăng nhập: có thể xem danh mục PC/linh kiện, tìm kiếm, lọc và xem thông số.
- Đăng nhập mới dùng được giỏ hàng, yêu thích, lưu cấu hình và thanh toán.
- Tài khoản cũ và đơn hàng cũ phải còn nguyên.
- Dữ liệu giá/tồn kho trong seed chỉ để trình diễn đồ án; cần tự cập nhật trước khi kinh doanh thật.
