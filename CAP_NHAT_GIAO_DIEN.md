# Bản nâng cấp TechShop PC – Retail UI + nghiệp vụ thương mại

## Giao diện

- Chuyển đầu trang sang phong cách bán lẻ sáng: thanh thông tin, header vàng, ô tìm kiếm lớn, menu danh mục nền trắng.
- Bổ sung khối ưu đãi theo nhóm PC Gaming, card đồ họa và màn hình.
- Làm mới dải danh mục, bộ lọc, thẻ sản phẩm, nút mua và footer.
- Giữ nguyên ID, API và các luồng đang hoạt động để tránh làm hỏng đăng nhập, giỏ hàng, thanh toán, đơn hàng và PC Builder.
- Bố cục co giãn cho màn hình nhỏ.

## Backend và SQLite schema v3

- Bổ sung bảng `stock_movements` để ghi lịch sử bán hàng, hủy đơn/nhập lại và điều chỉnh tồn kho.
- Bổ sung API `GET /api/admin/inventory` cho tổng quan tồn kho, hàng sắp hết và 100 biến động gần nhất.
- Bổ sung bảng `warranty_claims` và quy trình gửi yêu cầu bảo hành sau khi đơn đã giao.
- Khách tạo yêu cầu qua `POST /api/orders/{order_id}/warranty`; admin xem qua `GET /api/admin/warranty` và cập nhật qua `POST /api/admin/warranty/{claim_id}/status`.
- Khi tạo đơn, backend trừ tồn kho và ghi phiếu xuất; khi đơn bị hủy/hết hạn, backend nhập lại kho và ghi lịch sử.
- Database SQLite mẫu được đóng gói tại `data/techshop.db` với 40 sản phẩm, 40 bộ thông số và 2 tài khoản demo.

## Kiểm thử

- `python -m pytest tests -q`: 28 passed.
- `python -m compileall -q run.py manage.py server`: passed.
- `node --check public/app.js`: passed.

## Lưu ý

- Giao diện và nghiệp vụ được phát triển theo mô hình thương mại điện tử công khai, không sao chép mã nguồn hoặc tài sản độc quyền của Thế Giới Di Động.
- Dữ liệu sản phẩm/giá/tồn kho mẫu chỉ phục vụ demo.
- COD có thể chạy demo; OTP email/SMS và thanh toán online thật cần cấu hình nhà cung cấp.
- Bảo hành dùng thời hạn tháng trong `product_specs`, tính mẫu theo 30 ngày/tháng; cần điều chỉnh theo chính sách hãng khi vận hành thực tế.
- Các bài test không thay thế việc chạy trực tiếp trên máy Windows và kiểm tra giao diện ở trình duyệt của người dùng.
