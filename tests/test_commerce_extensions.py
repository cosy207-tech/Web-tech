
from .helpers import Client, Server


def test_stock_ledger_tracks_sale_cancel_and_admin_adjustment():
    srv = Server()
    try:
        admin = Client(srv).login("admin", "admin-password-1")
        customer = Client(srv).register("kho_test", "0907777001")
        before = srv.one("SELECT stock FROM products WHERE id=101")
        customer.add(101)
        order = customer.order()["order"]
        assert srv.one("SELECT stock FROM products WHERE id=101") == before - 1
        assert srv.one("SELECT COUNT(*) FROM stock_movements WHERE product_id=101 AND movement_type='sale'") == 1
        customer.post(f"/api/orders/{order['id']}/cancel", {})
        assert srv.one("SELECT stock FROM products WHERE id=101") == before
        assert srv.one("SELECT COUNT(*) FROM stock_movements WHERE product_id=101 AND movement_type='return'") == 1
        admin.call("PATCH", "/api/admin/products/101", {"stock": before + 3})
        inv = admin.get("/api/admin/inventory")
        assert inv["lowStock"] >= 0
        assert any(x["product_id"] == 101 for x in inv["movements"])
    finally:
        srv.stop()


def test_warranty_claim_after_delivery_and_admin_processing():
    srv = Server()
    try:
        admin = Client(srv).login("admin", "admin-password-1")
        customer = Client(srv).register("bh_test", "0907777002")
        customer.add(101)
        order = customer.order()["order"]
        for step in range(4):
            admin.post(f"/api/orders/{order['id']}/advance", {"from": step})
        claim = customer.post(f"/api/orders/{order['id']}/warranty", {
            "productId": 101, "reason": "Lỗi kỹ thuật", "description": "Máy tự khởi động lại khi chạy tải nặng."
        })
        assert claim["status"] == "received"
        rows = admin.get("/api/admin/warranty")["claims"]
        assert any(x["id"] == claim["claimId"] for x in rows)
        admin.post(f"/api/admin/warranty/{claim['claimId']}/status", {"status": "checking", "note": "Đã tiếp nhận kiểm tra."})
        own = customer.get(f"/api/orders/{order['id']}/warranty")["claims"]
        assert own[0]["status"] == "checking"
    finally:
        srv.stop()
