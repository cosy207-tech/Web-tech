"""Kết nối SQLite, lược đồ cơ sở dữ liệu và giao dịch."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  pw_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('admin','customer')),
  full_name TEXT NOT NULL DEFAULT '',
  phone TEXT NOT NULL DEFAULT '',
  email TEXT NOT NULL DEFAULT '',
  address TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_users_phone ON users(phone) WHERE phone<>'';
CREATE UNIQUE INDEX IF NOT EXISTS ux_users_email ON users(email) WHERE email<>'';

CREATE TABLE IF NOT EXISTS sessions(
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS rate_limits(key TEXT NOT NULL, ts INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ix_rate ON rate_limits(key, ts);

CREATE TABLE IF NOT EXISTS pending_registrations(
  username TEXT PRIMARY KEY,
  pw_hash TEXT NOT NULL,
  phone TEXT NOT NULL UNIQUE,
  email TEXT NOT NULL UNIQUE,
  code_hash TEXT NOT NULL,
  expires_at INTEGER NOT NULL,
  tries INTEGER NOT NULL DEFAULT 0,
  sent_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS otps(
  dest TEXT PRIMARY KEY,
  user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
  code_hash TEXT NOT NULL,
  expires_at INTEGER NOT NULL,
  tries INTEGER NOT NULL DEFAULT 0,
  sent_at INTEGER NOT NULL,
  reset_hash TEXT NOT NULL DEFAULT '',
  reset_expires INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS products(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  category TEXT NOT NULL,
  color TEXT NOT NULL DEFAULT '#6b7a99',
  spec TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  price INTEGER NOT NULL CHECK(price>0),
  old_price INTEGER NOT NULL DEFAULT 0,
  stock INTEGER NOT NULL CHECK(stock>=0),
  variants TEXT NOT NULL DEFAULT '[]',
  image TEXT NOT NULL DEFAULT '',
  active INTEGER NOT NULL DEFAULT 1,
  created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS product_specs(
  product_id INTEGER PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
  brand TEXT NOT NULL DEFAULT '',
  model TEXT NOT NULL DEFAULT '',
  socket TEXT NOT NULL DEFAULT '',
  memory_type TEXT NOT NULL DEFAULT '',
  form_factor TEXT NOT NULL DEFAULT '',
  supported_form_factors TEXT NOT NULL DEFAULT '',
  chipset TEXT NOT NULL DEFAULT '',
  capacity_gb INTEGER NOT NULL DEFAULT 0,
  ram_gb INTEGER NOT NULL DEFAULT 0,
  gpu_memory_gb INTEGER NOT NULL DEFAULT 0,
  tdp_watts INTEGER NOT NULL DEFAULT 0,
  recommended_psu_watts INTEGER NOT NULL DEFAULT 0,
  wattage INTEGER NOT NULL DEFAULT 0,
  interface TEXT NOT NULL DEFAULT '',
  cpu_model TEXT NOT NULL DEFAULT '',
  gpu_model TEXT NOT NULL DEFAULT '',
  use_case TEXT NOT NULL DEFAULT '',
  warranty_months INTEGER NOT NULL DEFAULT 12,
  attributes_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ix_product_specs_brand ON product_specs(brand);
CREATE INDEX IF NOT EXISTS ix_product_specs_socket ON product_specs(socket);
CREATE INDEX IF NOT EXISTS ix_product_specs_use_case ON product_specs(use_case);

CREATE TABLE IF NOT EXISTS pc_builds(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  total_price INTEGER NOT NULL CHECK(total_price>=0),
  compatibility_json TEXT NOT NULL DEFAULT '{}',
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_pc_builds_user ON pc_builds(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS pc_build_items(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  build_id INTEGER NOT NULL REFERENCES pc_builds(id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  product_id INTEGER NOT NULL REFERENCES products(id),
  product_name TEXT NOT NULL,
  price_snapshot INTEGER NOT NULL CHECK(price_snapshot>=0),
  UNIQUE(build_id, role)
);
CREATE INDEX IF NOT EXISTS ix_pc_build_items_build ON pc_build_items(build_id);

CREATE TABLE IF NOT EXISTS wishlist(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  product_id INTEGER NOT NULL REFERENCES products(id),
  PRIMARY KEY(user_id, product_id)
);

CREATE TABLE IF NOT EXISTS cart_items(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  product_id INTEGER NOT NULL REFERENCES products(id),
  variant INTEGER NOT NULL DEFAULT 0,
  qty INTEGER NOT NULL CHECK(qty>0),
  selected INTEGER NOT NULL DEFAULT 1,
  added_at INTEGER NOT NULL,
  PRIMARY KEY(user_id, product_id, variant)
);

CREATE TABLE IF NOT EXISTS checkout_codes(
  code TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
  created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS orders(
  id TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  name TEXT NOT NULL,
  phone TEXT NOT NULL,
  address TEXT NOT NULL,
  coupon TEXT NOT NULL DEFAULT '',
  subtotal INTEGER NOT NULL,
  discount INTEGER NOT NULL,
  shipping INTEGER NOT NULL,
  total INTEGER NOT NULL,
  pay_method TEXT NOT NULL CHECK(pay_method IN ('cod','bank','card')),
  paid INTEGER NOT NULL DEFAULT 0,
  paid_at INTEGER,
  status INTEGER NOT NULL DEFAULT 0 CHECK(status BETWEEN 0 AND 4),
  status_log TEXT NOT NULL,
  cancelled INTEGER NOT NULL DEFAULT 0,
  cancelled_at INTEGER,
  cancel_reason TEXT NOT NULL DEFAULT '',
  refund_state TEXT NOT NULL DEFAULT 'none' CHECK(refund_state IN ('none','due','done')),
  eta_from INTEGER NOT NULL,
  eta_to INTEGER NOT NULL,
  review TEXT,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_orders_user ON orders(user_id, created_at);
CREATE INDEX IF NOT EXISTS ix_orders_created ON orders(created_at);

CREATE TABLE IF NOT EXISTS order_items(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  product_id INTEGER NOT NULL REFERENCES products(id),
  name TEXT NOT NULL,
  qty INTEGER NOT NULL CHECK(qty>0),
  price INTEGER NOT NULL,
  is_gift INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_items_order ON order_items(order_id);
CREATE INDEX IF NOT EXISTS ix_items_product ON order_items(product_id);

CREATE TABLE IF NOT EXISTS order_edits(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id),
  old_value TEXT NOT NULL,
  created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS returns(
  order_id TEXT PRIMARY KEY REFERENCES orders(id) ON DELETE CASCADE,
  reason TEXT NOT NULL,
  note TEXT NOT NULL,
  images TEXT NOT NULL DEFAULT '[]',
  account TEXT NOT NULL DEFAULT '',
  fast INTEGER NOT NULL,
  due_at INTEGER NOT NULL,
  status INTEGER NOT NULL DEFAULT 0 CHECK(status BETWEEN 0 AND 3),
  status_log TEXT NOT NULL,
  rejected_at INTEGER,
  shipment TEXT,
  created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS reviews(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id INTEGER NOT NULL REFERENCES products(id),
  order_id TEXT NOT NULL REFERENCES orders(id),
  user_id INTEGER NOT NULL REFERENCES users(id),
  rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
  text TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  UNIQUE(order_id, product_id)
);
CREATE INDEX IF NOT EXISTS ix_reviews_product ON reviews(product_id);

CREATE TABLE IF NOT EXISTS payment_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  provider TEXT NOT NULL,
  txn_id TEXT NOT NULL,
  order_id TEXT NOT NULL DEFAULT '',
  amount INTEGER NOT NULL,
  result TEXT NOT NULL,
  raw TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  UNIQUE(provider, txn_id)
);

CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER,
  action TEXT NOT NULL,
  target TEXT NOT NULL DEFAULT '',
  detail TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS stock_movements(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id INTEGER NOT NULL REFERENCES products(id),
  user_id INTEGER REFERENCES users(id),
  movement_type TEXT NOT NULL CHECK(movement_type IN ('adjustment','sale','return','restock')),
  quantity_delta INTEGER NOT NULL,
  stock_before INTEGER NOT NULL,
  stock_after INTEGER NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_stock_movements_product ON stock_movements(product_id, created_at DESC);

CREATE TABLE IF NOT EXISTS warranty_claims(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id TEXT NOT NULL REFERENCES orders(id),
  user_id INTEGER NOT NULL REFERENCES users(id),
  product_id INTEGER NOT NULL REFERENCES products(id),
  reason TEXT NOT NULL,
  description TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'received' CHECK(status IN ('received','checking','repairing','done','rejected')) ,
  admin_note TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_warranty_user ON warranty_claims(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_warranty_status ON warranty_claims(status, created_at DESC);
"""

SCHEMA_VERSION = 4


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=15, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    def init(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = self.connect()
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError("Cơ sở dữ liệu thuộc phiên bản mới hơn mã nguồn.")
            conn.executescript(SCHEMA)
            conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        finally:
            conn.close()

    @contextmanager
    def read(self):
        conn = self.connect()
        try:
            conn.execute("BEGIN")  # ảnh chụp nhất quán cho nhiều câu đọc
            yield conn
        finally:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            conn.close()

    @contextmanager
    def tx(self):
        """Giao dịch ghi: khóa ghi ngay từ đầu nên kiểm tra rồi cập nhật là nguyên tử."""
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
