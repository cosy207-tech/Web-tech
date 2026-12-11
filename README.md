# TechShop PC — Website bán PC và linh kiện máy tính

TechShop được định hướng lại thành cửa hàng PC chuyên dụng: PC Gaming, PC văn phòng, PC đồ họa/workstation, CPU, VGA, mainboard, RAM, SSD/HDD, nguồn, case, tản nhiệt, màn hình và gaming gear.

Dự án sử dụng **Python + Starlette + SQLite + HTML/CSS/JavaScript thuần**. Backend giữ vai trò xác thực, kiểm tra tồn kho, giá, đơn hàng và thanh toán; frontend chỉ hiển thị và gọi API.

## 1. Điểm mới của phiên bản PC

- Giao diện bán lẻ được làm mới theo hướng thương mại điện tử phổ thông: đầu trang vàng, thanh tìm kiếm lớn, danh mục nhanh, khối ưu đãi, banner PC và thẻ sản phẩm; giữ nhận diện TechShop riêng.
- Khách vãng lai có thể xem danh mục, chi tiết, thông số và đánh giá sản phẩm mà không cần đăng nhập; đăng nhập chỉ bắt buộc khi dùng giỏ hàng, yêu thích, lưu cấu hình và thanh toán.
- Trang sản phẩm có thông số kỹ thuật có cấu trúc: thương hiệu, socket, chuẩn RAM, form factor, công suất, dung lượng, giao tiếp, nhu cầu sử dụng và thời gian bảo hành.
- **PC Builder**: chọn CPU, mainboard, RAM, VGA, SSD/HDD, PSU, case và tản nhiệt; backend kiểm tra các điều kiện cơ bản về socket, DDR4/DDR5, kích thước mainboard, socket tản nhiệt và công suất nguồn.
- Có thể lưu cấu hình PC vào tài khoản hoặc thêm toàn bộ linh kiện của cấu hình vào giỏ hàng.
- Giữ nghiệp vụ tài khoản, OTP, giỏ hàng, coupon, đặt hàng, thanh toán demo, theo dõi đơn, đánh giá, đổi trả, yêu cầu bảo hành và trang quản trị. Có sổ lịch sử xuất/nhập/điều chỉnh tồn kho và màn API tổng quan kho cho admin.
- CSDL được nâng lên schema version 3; các bảng đơn hàng/tài khoản hiện có không bị xóa.

## 2. Chạy trên Windows bằng VS Code

Mở VS Code tại đúng thư mục có `run.py`, `manage.py` và `requirements.txt`. Dự án có sẵn task trong `.vscode/tasks.json`: nhấn **Ctrl + Shift + B** và chọn **TechShop: Khởi động (tự chuẩn bị môi trường)**. Task tự tạo `.venv`, cài thư viện, tạo `.env` nếu chưa có, nạp dữ liệu PC lần đầu rồi chạy server. Không cần kích hoạt `Activate.ps1` hoặc thay Execution Policy.

Mở `http://127.0.0.1:8000`. Hướng dẫn từng bước nằm trong `HUONG_DAN_CHAY_VS_CODE.md`.

### Tài khoản demo

| Vai trò | Tài khoản | Mật khẩu |
|---|---|---|
| Khách hàng | `khach` | `123456` |
| Quản trị | `admin` | `admin12345` |

Chế độ demo hiển thị OTP trên giao diện và mô phỏng một số phương thức thanh toán. Không dùng tài khoản hoặc cấu hình demo để bán hàng thật.

### Những lần chạy tiếp theo

```powershell
.\.venv\Scripts\Activate.ps1
python run.py
```

Nếu Terminal đang ở sai thư mục, dùng `cd` tới thư mục chứa `run.py` trước. Không chạy `python manage.py init` mỗi lần mở website; chỉ cần chạy lại khi muốn thêm những sản phẩm mẫu mới hoặc nâng cấp dữ liệu PC.

## 3. Cập nhật dự án cũ mà giữ database

Nếu bạn đã có dữ liệu TechShop trước đó:

1. Sao lưu thư mục `data/` và file `.env` ra nơi khác.
2. Cập nhật mã nguồn từ bản này, nhưng **giữ nguyên `data/` và `.env`**.
3. Kích hoạt `.venv`, cài thư viện nếu `requirements.txt` thay đổi.
4. Chạy một lần `python manage.py init`.

Lệnh `init` có tính idempotent đối với dữ liệu mẫu: chỉ thêm sản phẩm mẫu có ID chưa tồn tại, không xóa bảng, đơn hàng, tài khoản hoặc ghi đè giá/tồn kho/hình ảnh của các sản phẩm đã có. Thông số kỹ thuật mẫu được thêm/cập nhật trong `product_specs`. Database cũ được tạo các bảng schema version 3 khi ứng dụng khởi động.

## 4. Cơ sở dữ liệu

File SQLite mẫu đã được đóng gói sẵn: `data/techshop.db` (40 sản phẩm, 40 bộ thông số, 2 tài khoản demo). Khi chạy lần đầu, ứng dụng tự kiểm tra schema; nếu bạn muốn dùng dữ liệu riêng, hãy sao lưu database mẫu rồi thay bằng database của bạn.

| Bảng | Vai trò |
|---|---|
| `users`, `sessions`, `otps`, `rate_limits` | Tài khoản, phiên đăng nhập, OTP và giới hạn yêu cầu |
| `products` | Danh mục sản phẩm, giá, tồn kho, biến thể và ảnh |
| `product_specs` | Thông số phần cứng có cấu trúc để lọc và kiểm tra cấu hình PC |
| `pc_builds` | Cấu hình PC người dùng lưu |
| `pc_build_items` | Linh kiện trong cấu hình đã lưu, có snapshot tên/giá tại thời điểm lưu |
| `wishlist`, `cart_items`, `checkout_codes` | Yêu thích, giỏ hàng và phiên thanh toán |
| `orders`, `order_items`, `order_edits` | Đơn hàng, chi tiết và lịch sử điều chỉnh |
| `returns`, `reviews`, `payment_events` | Đổi trả, đánh giá và sự kiện thanh toán |
| `audit_log` | Nhật ký thao tác quản trị |
| `stock_movements` | Lịch sử xuất bán, nhập lại khi hủy đơn và điều chỉnh tồn kho |
| `warranty_claims` | Yêu cầu bảo hành, trạng thái tiếp nhận/kiểm tra/sửa chữa/hoàn tất/từ chối |

Chi tiết quan hệ xem `DATABASE_PC.md`.

## 5. Kiểm tra tương thích PC — phạm vi

PC Builder hiện kiểm tra:

- Socket CPU và socket mainboard.
- Loại RAM DDR4/DDR5 và chuẩn RAM mainboard.
- Form factor mainboard so với danh sách form factor case hỗ trợ.
- Socket CPU so với danh sách socket tản nhiệt công bố.
- Công suất PSU theo mức khuyến nghị GPU và ước tính CPU/GPU.
- Tồn kho của từng linh kiện.

Đây là kiểm tra hỗ trợ lựa chọn trong đồ án, **không thay thế việc đối chiếu QVL RAM, BIOS, kích thước VGA/tản, đầu cấp nguồn, số khe/kết nối, độ dài GPU, clearance của case và hướng dẫn nhà sản xuất**. Khi bán hàng thật cần xác minh từng linh kiện cụ thể.

## 6. Dữ liệu sản phẩm

`server/seed_products.json` chứa 40 sản phẩm mẫu PC/linh kiện. `server/seed_product_specs.json` chứa thông số kỹ thuật cho PC Builder và bộ lọc.

Giá, tồn kho, khuyến mãi và mô tả trong hai file seed là **dữ liệu minh họa cho đồ án**, không phải báo giá thị trường hiện hành. Hãy thay bằng thông tin từ nhà cung cấp trước khi vận hành thật.

Danh mục demo mở rộng thêm 13 linh kiện. Giá và số lượng là dữ liệu mô phỏng. Nguồn thông số của từng mẫu nằm trong `server/demo_product_specs.json`. Tạo cơ sở dữ liệu demo riêng, rồi chạy với `DATA_DIR` trỏ tới đó:

```powershell
python manage.py init-demo-catalog
$env:APP_ENV = 'development'
$env:DEMO_MODE = '1'
$env:DATA_DIR = (Resolve-Path 'data/demo-catalog').Path
$env:PORT = '8010'
$env:PUBLIC_URL = 'http://localhost:8010'
python run.py
```

Agent chọn cấu hình trong ngân sách theo thông số và mục đích sử dụng. Yêu cầu «rẻ nhất» vẫn ưu tiên tổng giá thấp nhất. Nếu cả danh mục chưa có cấu hình tương thích trong ngân sách, Agent báo số tiền thiếu so với cấu hình tương thích có giá thấp nhất.

Nạp/cập nhật sản phẩm thủ công:

```powershell
python manage.py import-products duong-dan-file.json
```

Dùng `--update` chỉ khi bạn chủ động muốn cập nhật bản ghi có ID trùng. Không dùng tùy chọn này nếu cần giữ giá, tồn kho hoặc nội dung do admin đã chỉnh trên website.

## 7. Quản lý kho và bảo hành

- Khi tạo đơn, hệ thống ghi nhận phiếu xuất kho; khi đơn bị hủy/hết hạn, tồn kho được cộng lại và ghi lịch sử nhập lại.
- Admin có thể xem tổng quan kho và 100 lần biến động gần nhất qua `GET /api/admin/inventory`.
- Khách có thể gửi yêu cầu bảo hành từ chi tiết đơn đã giao thành công. Backend kiểm tra sản phẩm thuộc đơn, thời hạn bảo hành theo `product_specs.warranty_months` và yêu cầu đang xử lý.
- Admin xem yêu cầu qua `GET /api/admin/warranty` và cập nhật qua `POST /api/admin/warranty/{claim_id}/status`.
- Thời hạn mẫu được tính theo số tháng × 30 ngày; cần thay bằng chính sách thực tế theo hãng/nhà cung cấp khi vận hành.

## 8. Gmail OTP và thanh toán

- OTP demo được hiển thị trong luồng thử nghiệm. Để gửi email thật cần cấu hình SMTP trong `.env` (Gmail dùng App Password); để gửi SMS cần nhà cung cấp có API.
- COD dùng được cho demo. Chuyển khoản và VNPAY chỉ hiện khi điền đúng thông tin cấu hình; không coi chế độ demo là giao dịch thật.
- Không chia sẻ `.env`, `SECRET_KEY`, mật khẩu ứng dụng Gmail hoặc khóa VNPAY.

## 9. Kiểm thử

Cài dependencies kiểm thử và chạy:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest tests -q
```

Bộ kiểm thử trong bản này bao gồm tài khoản, OTP, giỏ hàng, đơn hàng, thanh toán, đổi trả, dữ liệu thông số PC, PC Builder, lịch sử kho và yêu cầu bảo hành.

## 10. Cấu trúc thư mục

```text
techshop/
├── server/
│   ├── api/             # auth, shop, orders, payments, admin, PC Builder
│   ├── db.py            # schema SQLite v3
│   ├── services.py      # sản phẩm, giỏ hàng, đơn hàng
│   ├── seed_products.json
│   └── seed_product_specs.json
├── public/
│   ├── assets/          # banner và ảnh nhóm linh kiện PC
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── tests/
├── data/                # database demo SQLite đi kèm; ảnh tải lên phát sinh khi chạy
├── manage.py
└── run.py
```
