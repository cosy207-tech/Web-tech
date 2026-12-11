# Thiết kế cơ sở dữ liệu TechShop PC

Database: SQLite, schema version 3. Tài liệu này mô tả các bảng chính và phần mở rộng dành cho PC Builder.

## Quan hệ nghiệp vụ chính

```mermaid
erDiagram
    USERS ||--o{ SESSIONS : owns
    USERS ||--o{ CART_ITEMS : has
    USERS ||--o{ WISHLIST : saves
    USERS ||--o{ ORDERS : places
    USERS ||--o{ PC_BUILDS : saves
    PRODUCTS ||--o| PRODUCT_SPECS : describes
    PRODUCTS ||--o{ CART_ITEMS : selected
    PRODUCTS ||--o{ WISHLIST : liked
    PRODUCTS ||--o{ ORDER_ITEMS : ordered
    PRODUCTS ||--o{ REVIEWS : reviewed
    PC_BUILDS ||--|{ PC_BUILD_ITEMS : contains
    PRODUCTS ||--o{ PC_BUILD_ITEMS : component
    ORDERS ||--|{ ORDER_ITEMS : contains
    ORDERS ||--o| RETURNS : may_have
    ORDERS ||--o{ ORDER_EDITS : history
    ORDERS ||--o{ PAYMENT_EVENTS : payment
    PRODUCTS ||--o{ STOCK_MOVEMENTS : stock_log
    PRODUCTS ||--o{ WARRANTY_CLAIMS : warranty
    ORDERS ||--o{ WARRANTY_CLAIMS : requests
    USERS ||--o{ WARRANTY_CLAIMS : creates
```

## Bảng mở rộng chuyên PC

### `product_specs`

- `product_id`: PK/FK tới `products.id`.
- `brand`, `model`: thương hiệu và model.
- `socket`: socket CPU/mainboard hoặc danh sách socket tản nhiệt hỗ trợ.
- `memory_type`: chuẩn RAM, ví dụ DDR4 hoặc DDR5.
- `form_factor`, `supported_form_factors`: kích thước mainboard/case.
- `chipset`, `capacity_gb`, `ram_gb`, `gpu_memory_gb`.
- `tdp_watts`, `recommended_psu_watts`, `wattage`.
- `interface`, `cpu_model`, `gpu_model`, `use_case`, `warranty_months`.
- `attributes_json`: thuộc tính bổ sung dạng JSON, ví dụ tốc độ RAM hoặc tần số quét màn hình.

### `pc_builds`

Lưu cấu hình do tài khoản tạo: tên cấu hình, tổng giá tại thời điểm lưu, kết quả kiểm tra tương thích và thời điểm tạo.

### `pc_build_items`

Lưu từng vai trò linh kiện (`cpu`, `motherboard`, `ram`, `gpu`, `storage`, `psu`, `case`, `cooler`) cùng ID sản phẩm, tên và giá snapshot. Ràng buộc `UNIQUE(build_id, role)` bảo đảm một cấu hình không có hai linh kiện cùng vai trò.

## Bảng thương mại kế thừa

- `products`: dữ liệu danh mục, giá, tồn kho, ảnh và biến thể.
- `cart_items`: giỏ hàng theo người dùng, sản phẩm và biến thể.
- `orders`, `order_items`: đơn hàng và snapshot tên/giá tại thời điểm đặt.
- `users`, `sessions`, `otps`: tài khoản, phiên, đặt lại mật khẩu.
- `reviews`, `returns`, `payment_events`, `audit_log`: hậu mãi, đánh giá, thanh toán và nhật ký.
- `stock_movements`: ghi lại xuất kho khi tạo đơn, nhập lại khi hủy đơn và điều chỉnh thủ công.
- `warranty_claims`: lưu yêu cầu bảo hành theo đơn hàng/sản phẩm, lý do, mô tả, trạng thái và ghi chú xử lý.

## Nguyên tắc dữ liệu

1. Ẩn sản phẩm thay vì xóa cứng để lịch sử đơn hàng/đánh giá vẫn còn tham chiếu.
2. Tên và giá trong `order_items` là snapshot, không thay đổi khi sản phẩm được chỉnh giá về sau.
3. Giá và tồn kho được kiểm tra lại ở backend trước khi tạo đơn.
4. `product_specs` bổ sung thông số phần cứng nhưng không thay thế bảng `products`.
5. Migration schema version 3 chỉ tạo bảng/index mới; không xóa `users`, `orders`, `order_items` hoặc dữ liệu hiện có.
