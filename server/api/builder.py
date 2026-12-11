"""Công cụ cấu hình PC: kiểm tra tương thích, lưu cấu hình và thêm cả bộ vào giỏ."""
import json
import math

from .. import clock, services
from ..errors import ApiError
from ..web import route

ROLES = {
    "cpu": "CPU",
    "motherboard": "Mainboard",
    "ram": "RAM",
    "gpu": "Card đồ họa",
    "storage": "Ổ cứng",
    "psu": "Nguồn - Case - Tản",
    "case": "Nguồn - Case - Tản",
    "cooler": "Nguồn - Case - Tản",
}
REQUIRED = ("cpu", "motherboard", "ram", "storage", "psu", "case")
PSU_HEADROOM_WATTS = 100


def _load_components(conn, component_ids):
    selected = {}
    for role, raw_id in component_ids.items():
        if role not in ROLES or raw_id in (None, "", 0, "0"):
            continue
        try:
            pid = int(raw_id)
        except (TypeError, ValueError):
            raise ApiError(400, "Linh kiện trong cấu hình không hợp lệ.") from None
        row = conn.execute(
            "SELECT p.*, s.brand,s.model,s.socket,s.memory_type,s.form_factor,s.supported_form_factors,"
            "s.chipset,s.capacity_gb,s.ram_gb,s.gpu_memory_gb,s.tdp_watts,s.recommended_psu_watts,"
            "s.wattage,s.interface,s.cpu_model,s.gpu_model,s.use_case,s.warranty_months,s.attributes_json "
            "FROM products p LEFT JOIN product_specs s ON s.product_id=p.id "
            "WHERE p.id=? AND p.active=1", (pid,)).fetchone()
        if not row:
            raise ApiError(404, "Một linh kiện trong cấu hình không còn được bán.")
        if role in ("psu", "case", "cooler"):
            if row["category"] != "Nguồn - Case - Tản":
                raise ApiError(400, "Danh mục linh kiện không đúng với vị trí cấu hình.")
            if role == "psu" and not row["wattage"]:
                raise ApiError(400, "Linh kiện được chọn không phải bộ nguồn.")
            if role == "case" and not row["supported_form_factors"]:
                raise ApiError(400, "Linh kiện được chọn không phải vỏ case.")
            if role == "cooler" and row["interface"] != "CPU Cooler":
                raise ApiError(400, "Linh kiện được chọn không phải tản nhiệt CPU.")
        elif row["category"] != ROLES[role]:
            raise ApiError(400, "Danh mục linh kiện không đúng với vị trí cấu hình.")
        selected[role] = dict(row)
    return selected


def _check(conn, component_ids):
    if not isinstance(component_ids, dict):
        raise ApiError(400, "Cấu hình PC không hợp lệ.")
    items = _load_components(conn, component_ids)
    missing = [role for role in REQUIRED if role not in items]
    errors, warnings = [], []
    if missing:
        errors.append("Cần chọn đủ: " + ", ".join(missing) + ".")
    if errors:
        return {"compatible": False, "errors": errors, "warnings": warnings, "total": 0, "items": []}

    errors, warnings, _, min_psu = evaluate_components(items)
    for row in items.values():
        if int(row["stock"] or 0) <= 0:
            errors.append(f"{row['name']} hiện đã hết hàng.")
    total = sum(int(row["price"]) for row in items.values())
    result_items = [{"role": role, "productId": row["id"], "name": row["name"],
                     "price": row["price"], "stock": row["stock"]}
                    for role, row in items.items()]
    return {"compatible": not errors, "errors": errors, "warnings": warnings,
            "total": total, "recommendedPsu": min_psu, "items": result_items}


def evaluate_components(items):
    """Đánh giá các quy tắc PC Builder trên linh kiện đã được xác thực."""
    errors, warnings, unknown = [], [], []
    cpu, board, ram = (items.get(role, {}) for role in ("cpu", "motherboard", "ram"))
    if not (cpu.get("socket") and board.get("socket")):
        unknown.append("Socket CPU và mainboard")
    elif cpu["socket"] != board["socket"]:
        errors.append(f"CPU dùng socket {cpu['socket']} nhưng mainboard dùng {board['socket']}.")
    if not (board.get("memory_type") and ram.get("memory_type")):
        unknown.append("Chuẩn RAM và mainboard")
    elif board["memory_type"] != ram["memory_type"]:
        errors.append(f"Mainboard hỗ trợ {board['memory_type']} nhưng RAM bạn chọn là {ram['memory_type']}.")

    case = items.get("case", {})
    supported = [x.strip().lower() for x in (case.get("supported_form_factors") or "").split(",") if x.strip()]
    board_size = (board.get("form_factor") or "").strip().lower()
    if not (supported and board_size):
        unknown.append("Kích thước mainboard và vỏ case")
    elif board_size not in supported:
        errors.append(f"Vỏ case hỗ trợ {', '.join(supported)} nhưng mainboard có kích thước {board['form_factor']}.")

    cooler = items.get("cooler")
    if cooler:
        cooler_sockets = [x.strip().lower() for x in (cooler["socket"] or "").split(",") if x.strip()]
        if not (cooler_sockets and cpu.get("socket")):
            unknown.append("Socket tản nhiệt CPU")
        elif cpu["socket"].lower() not in cooler_sockets:
            errors.append(f"Tản nhiệt không công bố hỗ trợ socket {cpu['socket']}.")

    gpu = items.get("gpu")
    cpu_tdp = int(cpu.get("tdp_watts") or 0)
    gpu_tdp = int(gpu["tdp_watts"] or 0) if gpu else 0
    min_psu = max(int(gpu["recommended_psu_watts"] or 0) if gpu else 0,
                  int(math.ceil((cpu_tdp + gpu_tdp + 150) * 1.2 / 50) * 50))
    wattage = items.get("psu", {}).get("wattage")
    if not wattage or not cpu_tdp or (gpu and not (gpu_tdp or gpu["recommended_psu_watts"])):
        unknown.append("Công suất nguồn cho CPU và GPU đã chọn")
    if wattage and wattage < min_psu:
        errors.append(f"Nguồn {wattage}W thấp hơn mức khuyến nghị khoảng {min_psu}W cho cấu hình này.")
    elif wattage and wattage < min_psu + PSU_HEADROOM_WATTS:
        warnings.append("Nguồn đáp ứng mức ước tính tối thiểu; nên cân nhắc dư công suất nếu dự định nâng cấp.")
    return errors, warnings, unknown, min_psu


@route("POST", "/api/pc-builder/check", auth=None)
def check_build(ctx):
    components = ctx.body.get("components", {})
    with ctx.db.read() as conn:
        return _check(conn, components)


@route("POST", "/api/pc-builder/save")
def save_build(ctx):
    components = ctx.body.get("components", {})
    name = str(ctx.body.get("name", "Cấu hình PC của tôi")).strip()[:100] or "Cấu hình PC của tôi"
    with ctx.db.tx() as conn:
        checked = _check(conn, components)
        if not checked["compatible"]:
            raise ApiError(400, "Cấu hình còn điểm chưa tương thích.", errors=checked["errors"])
        cur = conn.execute("INSERT INTO pc_builds(user_id,name,total_price,compatibility_json,created_at) VALUES(?,?,?,?,?)",
                           (ctx.user["id"], name, checked["total"], json.dumps(checked, ensure_ascii=False), clock.now_ms()))
        build_id = cur.lastrowid
        for item in checked["items"]:
            conn.execute("INSERT INTO pc_build_items(build_id,role,product_id,product_name,price_snapshot) VALUES(?,?,?,?,?)",
                         (build_id, item["role"], item["productId"], item["name"], item["price"]))
    return {"ok": True, "buildId": build_id, "name": name, "total": checked["total"]}


@route("GET", "/api/pc-builder/builds")
def list_builds(ctx):
    with ctx.db.read() as conn:
        builds = conn.execute("SELECT id,name,total_price,created_at FROM pc_builds WHERE user_id=? ORDER BY id DESC LIMIT 50",
                              (ctx.user["id"],)).fetchall()
        out = []
        for build in builds:
            items = conn.execute("SELECT role,product_id,product_name,price_snapshot FROM pc_build_items WHERE build_id=? ORDER BY id",
                                 (build["id"],)).fetchall()
            out.append({"id": build["id"], "name": build["name"], "total": build["total_price"],
                        "createdAt": build["created_at"], "items": [dict(x) for x in items]})
    return {"builds": out}


@route("POST", "/api/pc-builder/add-to-cart")
def add_build_to_cart(ctx):
    components = ctx.body.get("components", {})
    uid = ctx.user["id"]
    with ctx.db.tx() as conn:
        checked = _check(conn, components)
        if not checked["compatible"]:
            raise ApiError(400, "Cấu hình chưa tương thích.", errors=checked["errors"])
        for item in checked["items"]:
            product = conn.execute("SELECT stock FROM products WHERE id=? AND active=1", (item["productId"],)).fetchone()
            current = conn.execute("SELECT COALESCE(SUM(qty),0) FROM cart_items WHERE user_id=? AND product_id=?",
                                   (uid, item["productId"])).fetchone()[0]
            if not product or current + 1 > product["stock"]:
                raise ApiError(409, f"Không đủ tồn kho cho {item['name']}.")
        for item in checked["items"]:
            conn.execute("INSERT INTO cart_items(user_id,product_id,variant,qty,selected,added_at) VALUES(?,?,0,1,1,?) "
                         "ON CONFLICT(user_id,product_id,variant) DO UPDATE SET qty=qty+1,selected=1",
                         (uid, item["productId"], clock.now_ms()))
        return services.cart_view(conn, uid)
