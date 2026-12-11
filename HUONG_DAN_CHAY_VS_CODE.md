# Chạy TechShop PC trong VS Code (Windows)

## Mở đúng thư mục

Trong VS Code chọn **File → Open Folder** và mở chính thư mục chứa `run.py`, `manage.py` và `requirements.txt`.

Ví dụ theo máy trong hướng dẫn:

```text
C:\Users\NHẬT HUY\Downloads\techshop\techshop
```

Không mở thư mục cha `Downloads\techshop` nếu bên trong còn một thư mục `techshop` khác chứa mã nguồn.

## Chạy lần đầu

1. Đảm bảo Python Launcher có sẵn: mở Terminal và gõ `py --version`.
2. Nhấn `Ctrl + Shift + B`.
3. Chọn task **TechShop: Khởi động (tự chuẩn bị môi trường)** nếu VS Code hỏi.
4. Task tự tạo `.venv`, cài `requirements.txt`, tạo `.env` từ `.env.demo` nếu chưa có, nạp dữ liệu PC lần đầu và chạy `run.py`.
5. Mở trình duyệt tại `http://127.0.0.1:8000`.

Task dùng trực tiếp `.venv\Scripts\python.exe`; không cần chạy `Activate.ps1`, không cần đổi Execution Policy và không cần mở CMD riêng.

## Từ lần chạy tiếp theo

Chỉ cần mở đúng thư mục dự án trong VS Code và nhấn `Ctrl + Shift + B`. Task không chạy lại `manage.py init` sau khi đã tạo file đánh dấu `.techshop_pc_seed_v2`.

Để dừng máy chủ, chọn Terminal đang chạy và nhấn `Ctrl + C`.

## Nếu muốn chạy thủ công

Mở Terminal trong đúng thư mục dự án:

```powershell
if (-not (Test-Path '.venv\Scripts\python.exe')) { py -3 -m venv .venv }
if (-not (Test-Path '.env')) { Copy-Item '.env.demo' '.env' }
& '.venv\Scripts\python.exe' -m pip install -r requirements.txt
& '.venv\Scripts\python.exe' manage.py init
& '.venv\Scripts\python.exe' run.py
```

Chỉ chạy `manage.py init` lần đầu hoặc khi chủ động muốn nạp thêm sản phẩm mẫu PC. Lệnh này không xóa sản phẩm, tài khoản hay đơn hàng cũ; nó chỉ thêm ID mẫu chưa có và cập nhật bảng thông số `product_specs`.

## Dữ liệu cần giữ

- Giữ nguyên `data/` (database SQLite và ảnh được tải lên).
- Giữ nguyên `.env` (cấu hình cá nhân).
- Không xóa `.techshop_pc_seed_v2` nếu không có ý định nạp lại các sản phẩm seed.

## Tài khoản demo

- Khách hàng: `khach` / `123456`
- Quản trị: `admin` / `admin12345`

Ở chế độ demo, giá và tồn kho là dữ liệu mẫu. Không dùng tài khoản hoặc thông tin thanh toán demo để bán hàng thật.
