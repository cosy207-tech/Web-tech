"""Công cụ quản trị dòng lệnh. Xem: python manage.py -h"""
import argparse
import getpass
import json
import re
import secrets
import shutil
import sqlite3
import sys
import tarfile
from pathlib import Path

from server import clock, security, services, validate
from server.config import ROOT, Config, ConfigError, load_env_file
from server.db import Database
from server.errors import ApiError

SEED = ROOT / "server" / "seed_products.json"
PC_SPECS_SEED = ROOT / "server" / "seed_product_specs.json"
DEMO_PRODUCTS = ROOT / "server" / "demo_products.json"
DEMO_SPECS = ROOT / "server" / "demo_product_specs.json"


def import_products(db: Database, path: Path, update: bool) -> tuple[int, int]:
    """Nạp sản phẩm từ JSON. Mặc định chỉ thêm mã chưa có; --update ghi đè mã đã có."""
    items = json.loads(path.read_text(encoding="utf-8"))
    added = changed = 0
    with db.tx() as conn:
        for number, x in enumerate(items, 1):
            try:
                variants = x.get("variants") or []
                color = x.get("color", "#6b7a99")
                assert x["name"].strip() and x["category"] in services.CATEGORIES
                assert type(x["price"]) is int and x["price"] > 0 and type(x["stock"]) is int and x["stock"] >= 0
                assert re.fullmatch(r"#[0-9a-fA-F]{3,8}", color)
                assert all(len(v) == 2 and isinstance(v[0], str) and type(v[1]) is int and x["price"] + v[1] > 0 for v in variants)
                row = dict(id=int(x["id"]), name=x["name"].strip(), category=x["category"], color=color,
                           spec=x.get("spec", ""), description=x.get("description", ""), price=x["price"],
                           old_price=int(x.get("old_price", 0)), stock=x["stock"],
                           variants=json.dumps(variants, ensure_ascii=False))
            except (AssertionError, KeyError, TypeError, ValueError, AttributeError):
                raise SystemExit(f"Sản phẩm thứ {number} trong file không hợp lệ, không nạp gì cả.") from None
            if conn.execute("SELECT 1 FROM products WHERE id=?", (row["id"],)).fetchone():
                if not update:
                    continue
                sets = ", ".join(f"{k}=:{k}" for k in row if k != "id")
                conn.execute(f"UPDATE products SET {sets}, active=1 WHERE id=:id", row)
                changed += 1
            else:
                row["created_at"] = clock.now_ms()
                conn.execute(f"INSERT INTO products({', '.join(row)}) VALUES({', '.join(':' + k for k in row)})", row)
                added += 1
    return added, changed



def import_product_specs(db: Database, path: Path) -> int:
    """Nạp thông số kỹ thuật có cấu trúc cho bộ lọc và công cụ Build PC."""
    items = json.loads(path.read_text(encoding="utf-8"))
    columns = ("product_id", "brand", "model", "socket", "memory_type", "form_factor",
               "supported_form_factors", "chipset", "capacity_gb", "ram_gb", "gpu_memory_gb",
               "tdp_watts", "recommended_psu_watts", "wattage", "interface", "cpu_model",
               "gpu_model", "use_case", "warranty_months", "attributes_json")
    added = 0
    with db.tx() as conn:
        for number, item in enumerate(items, 1):
            try:
                row = {k: item.get(k, "" if k in ("brand", "model", "socket", "memory_type", "form_factor",
                       "supported_form_factors", "chipset", "interface", "cpu_model", "gpu_model", "use_case") else 0) for k in columns}
                row["product_id"] = int(row["product_id"])
                row["attributes_json"] = row.get("attributes_json") or "{}"
                for key in ("capacity_gb", "ram_gb", "gpu_memory_gb", "tdp_watts", "recommended_psu_watts", "wattage", "warranty_months"):
                    row[key] = int(row[key] or 0)
                if not conn.execute("SELECT 1 FROM products WHERE id=?", (row["product_id"],)).fetchone():
                    continue
            except (KeyError, TypeError, ValueError):
                raise SystemExit(f"Thông số sản phẩm thứ {number} không hợp lệ.") from None
            conn.execute(
                f"INSERT INTO product_specs({', '.join(columns)}) VALUES({', '.join(':' + k for k in columns)}) "
                "ON CONFLICT(product_id) DO UPDATE SET " + ", ".join(f"{k}=excluded.{k}" for k in columns if k != "product_id"), row)
            added += 1
    return added

def create_user(db: Database, username: str, password: str, role: str, phone="", email="") -> None:
    username = username.strip().lower()
    phone, email = validate.norm_phone(phone), email.strip().lower()
    if not validate.is_username(username):
        raise SystemExit("Tên đăng nhập gồm 3-20 ký tự: chữ không dấu, số, dấu _ hoặc .")
    if (phone and not validate.is_phone(phone)) or (email and not validate.is_email(email)):
        raise SystemExit("Số điện thoại hoặc email không hợp lệ.")
    try:
        validate.new_password(password, role)
        with db.tx() as conn:
            conn.execute("INSERT INTO users(username,pw_hash,role,phone,email,created_at) VALUES(?,?,?,?,?,?)",
                         (username, security.hash_password(password), role, phone, email, clock.now_ms()))
    except ApiError as err:
        raise SystemExit(err.message) from None
    except sqlite3.IntegrityError:
        raise SystemExit("Tên đăng nhập, số điện thoại hoặc email đã tồn tại.") from None


def ask_password() -> str:
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Mật khẩu: ")
    if first != getpass.getpass("Nhập lại mật khẩu: "):
        raise SystemExit("Hai mật khẩu chưa khớp.")
    return first


def backup(cfg: Config, target: Path) -> Path:
    """Sao lưu an toàn khi máy chủ đang chạy: bản chụp CSDL và ảnh tải lên."""
    folder = target / clock.vn().strftime("techshop-%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    cfg.upload_dir.mkdir(parents=True, exist_ok=True)
    source, copy = sqlite3.connect(cfg.db_path), sqlite3.connect(folder / "techshop.db")
    try:
        source.backup(copy)
        if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SystemExit("Bản sao lưu không toàn vẹn.")
    finally:
        source.close()
        copy.close()
    with tarfile.open(folder / "uploads.tar.gz", "w:gz") as tar:
        tar.add(cfg.upload_dir, arcname="uploads")
    return folder


def main() -> None:
    load_env_file(ROOT / ".env")
    parser = argparse.ArgumentParser(description="Quản trị TechShop")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("secret", help="tạo khóa bí mật ngẫu nhiên")
    p = sub.add_parser("init", help="tạo CSDL và nạp danh mục sản phẩm mẫu")
    p.add_argument("--no-products", action="store_true")
    p = sub.add_parser("init-demo-catalog", help="tạo CSDL demo riêng với danh mục mở rộng")
    p.add_argument("--data-dir", type=Path, default=ROOT / "data" / "demo-catalog")
    p = sub.add_parser("create-admin", help="tạo tài khoản quản trị")
    p.add_argument("username")
    p.add_argument("--phone", default="")
    p.add_argument("--email", default="")
    p = sub.add_parser("reset-password", help="đặt lại mật khẩu một tài khoản")
    p.add_argument("username")
    p = sub.add_parser("import-products", help="nạp sản phẩm từ file JSON")
    p.add_argument("file", type=Path)
    p.add_argument("--update", action="store_true")
    p = sub.add_parser("backup", help="sao lưu dữ liệu")
    p.add_argument("target", type=Path, nargs="?", default=ROOT / "backups")
    args = parser.parse_args()

    if args.cmd == "secret":
        print(secrets.token_hex(32))
        return
    try:
        cfg = Config()
    except ConfigError as err:
        sys.exit(f"Lỗi cấu hình: {err}")
    if args.cmd == "init-demo-catalog":
        target = args.data_dir.resolve()
        if target == cfg.data_dir.resolve():
            sys.exit("Hãy chọn thư mục demo riêng với dữ liệu cửa hàng.")
        try:
            target.mkdir(parents=True, exist_ok=False)
        except FileExistsError:
            sys.exit("Thư mục demo đã tồn tại. Hãy dùng thư mục mới.")
        demo = Database(target / "techshop.db")
        demo.init()
        for products_file, specs_file in ((SEED, PC_SPECS_SEED), (DEMO_PRODUCTS, DEMO_SPECS)):
            import_products(demo, products_file, update=False)
            import_product_specs(demo, specs_file)
        print(f"Đã tạo danh mục demo với giá và tồn kho giả lập tại {target}.")
        return
    db = Database(cfg.db_path)
    db.init()
    if args.cmd == "init":
        if not args.no_products:
            added, _ = import_products(db, SEED, update=False)
            print(f"Đã thêm {added} sản phẩm mẫu. Hãy kiểm tra lại giá và tồn kho trước khi bán.")
        spec_count = import_product_specs(db, PC_SPECS_SEED)
        print(f"Đã cập nhật thông số kỹ thuật PC cho {spec_count} sản phẩm.")
        if cfg.demo:
            with db.read() as conn:
                have = {r[0] for r in conn.execute("SELECT username FROM users")}
            if "khach" not in have:
                create_user(db, "khach", "123456", "customer", "0901234567", "khach@gmail.com")
            if "admin" not in have:
                create_user(db, "admin", "admin12345", "admin")
            print("Chế độ thử: khach / 123456, admin / admin12345")
        print(f"CSDL: {cfg.db_path}")
    elif args.cmd == "create-admin":
        create_user(db, args.username, ask_password(), "admin", args.phone, args.email)
        print("Đã tạo tài khoản quản trị.")
    elif args.cmd == "reset-password":
        with db.read() as conn:
            user = conn.execute("SELECT * FROM users WHERE username=?", (args.username.lower(),)).fetchone()
        if not user:
            sys.exit("Không có tài khoản này.")
        password = ask_password()
        try:
            validate.new_password(password, user["role"])
        except ApiError as err:
            sys.exit(err.message)
        with db.tx() as conn:
            conn.execute("UPDATE users SET pw_hash=? WHERE id=?", (security.hash_password(password), user["id"]))
            conn.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        print("Đã đổi mật khẩu và đăng xuất mọi phiên.")
    elif args.cmd == "import-products":
        added, changed = import_products(db, args.file, args.update)
        print(f"Thêm {added}, cập nhật {changed} sản phẩm.")
    elif args.cmd == "backup":
        print(f"Đã sao lưu vào {backup(cfg, args.target)}")


if __name__ == "__main__":
    main()
