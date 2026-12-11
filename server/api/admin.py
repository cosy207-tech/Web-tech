"""Quản trị sản phẩm."""
from .. import clock, services, uploads, validate as v
from ..errors import ApiError
from ..web import LARGE_BODY, route

MAX_PRICE = 10**10


def _price(body) -> int:
    return v.integer(body, "price", 1, MAX_PRICE, "Giá bán phải lớn hơn 0.")


@route("POST", "/api/admin/products", auth="admin", max_body=LARGE_BODY)
def add_product(ctx):
    name = v.text(ctx.body, "name", 160)
    category = v.text(ctx.body, "category", 40)
    if not name:
        raise ApiError(400, "Hãy nhập tên và giá hợp lệ.")
    price = _price(ctx.body)
    if category not in services.CATEGORIES:
        raise ApiError(400, "Danh mục không hợp lệ.")
    data = uploads.decode_image(ctx.body["image"]) if ctx.body.get("image") else None
    folder = ctx.cfg.upload_dir / "products"
    image = uploads.save(folder, data) if data else ""
    with ctx.db.tx() as conn:
        # Sản phẩm thêm tay bắt đầu từ 1000, tách khỏi mã của danh mục mẫu.
        pid = max(1000, conn.execute("SELECT COALESCE(MAX(id),0)+1 FROM products").fetchone()[0])
        conn.execute("INSERT INTO products(id,name,category,spec,description,price,stock,image,created_at) VALUES(?,?,?,?,?,?,20,?,?)",
                     (pid, name, category, "Hàng mới về", "Mô tả sản phẩm đang được cập nhật.", price, image, clock.now_ms()))
        services.audit(conn, ctx.user, "product.add", pid, name)
    return dict(id=pid)


@route("PATCH", "/api/admin/products/{pid}", auth="admin", max_body=LARGE_BODY)
def update_product(ctx):
    changes = {}
    if "price" in ctx.body:
        changes["price"] = _price(ctx.body)
    if "stock" in ctx.body:
        changes["stock"] = v.integer(ctx.body, "stock", 0, 10**6, "Tồn kho phải là số từ 0 trở lên.")
    data = uploads.decode_image(ctx.body["image"]) if "image" in ctx.body else None
    if not changes and data is None:
        raise ApiError(400, "Không có thay đổi nào.")
    folder = ctx.cfg.upload_dir / "products"
    old_image = ""
    with ctx.db.tx() as conn:
        row = _active(conn, ctx.params["pid"])
        if data is not None:
            changes["image"] = uploads.save(folder, data)
            old_image = row["image"]
        if "stock" in changes and changes["stock"] != row["stock"]:
            after = changes["stock"]
            conn.execute("INSERT INTO stock_movements(product_id,user_id,movement_type,quantity_delta,stock_before,stock_after,note,created_at) VALUES(?,?,?,?,?,?,?,?)",
                         (row["id"], ctx.user["id"], "adjustment", after-row["stock"], row["stock"], after, "Điều chỉnh tồn kho từ trang quản trị", clock.now_ms()))
        sets = ", ".join(f"{k}=?" for k in changes)  # tên cột cố định ở trên
        conn.execute(f"UPDATE products SET {sets} WHERE id=?", (*changes.values(), row["id"]))
        detail = ", ".join(f"{k}: {row[k]} -> {val}" for k, val in changes.items())
        services.audit(conn, ctx.user, "product.update", row["id"], detail)
    if old_image:
        (folder / old_image).unlink(missing_ok=True)
    return {"ok": True}


def _active(conn, value):
    row = None
    if value.isascii() and value.isdigit() and len(value) < 16:
        row = conn.execute("SELECT * FROM products WHERE id=? AND active=1", (int(value),)).fetchone()
    if not row:
        raise ApiError(404, "Sản phẩm không còn được bán.")
    return row


@route("DELETE", "/api/admin/products/{pid}", auth="admin")
def delete_product(ctx):
    # Ẩn thay vì xóa hẳn để đơn hàng cũ và đánh giá vẫn còn tham chiếu.
    with ctx.db.tx() as conn:
        row = _active(conn, ctx.params["pid"])
        conn.execute("UPDATE products SET active=0 WHERE id=?", (row["id"],))
        conn.execute("DELETE FROM cart_items WHERE product_id=?", (row["id"],))
        conn.execute("DELETE FROM wishlist WHERE product_id=?", (row["id"],))
        services.audit(conn, ctx.user, "product.delete", row["id"], row["name"])
    return {"ok": True}


@route("GET", "/api/admin/inventory", auth="admin")
def inventory(ctx):
    """Tổng quan tồn kho và lịch sử điều chỉnh kho."""
    with ctx.db.read() as conn:
        rows = conn.execute("SELECT p.id,p.name,p.category,p.stock,p.price,COALESCE(s.brand,'') brand FROM products p LEFT JOIN product_specs s ON s.product_id=p.id WHERE p.active=1 ORDER BY p.stock ASC,p.name COLLATE NOCASE LIMIT 500").fetchall()
        moves = conn.execute("SELECT m.id,m.product_id,p.name product_name,m.movement_type,m.quantity_delta,m.stock_before,m.stock_after,m.note,m.created_at,u.username FROM stock_movements m JOIN products p ON p.id=m.product_id LEFT JOIN users u ON u.id=m.user_id ORDER BY m.id DESC LIMIT 100").fetchall()
    return {"products":[dict(r) for r in rows],"movements":[dict(r) for r in moves],"lowStock":sum(1 for r in rows if r["stock"]<=5)}
