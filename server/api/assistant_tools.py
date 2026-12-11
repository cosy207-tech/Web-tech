"""Các phép tra cứu chỉ đọc dành cho TechShop AI."""
import json
import re
import unicodedata
from urllib.parse import quote

from .. import services
from ..errors import ApiError
from . import assistant_optimizer, builder

SPEC_FIELDS = (
    "brand", "model", "socket", "memory_type", "form_factor", "supported_form_factors",
    "chipset", "capacity_gb", "ram_gb", "gpu_memory_gb", "tdp_watts", "recommended_psu_watts",
    "wattage", "interface", "cpu_model", "gpu_model", "use_case", "warranty_months",
)
PRODUCT_SELECT = (
    "SELECT p.id,p.name,p.category,p.price,p.stock,p.image,p.spec,p.description," +
    ",".join(f"s.{field}" for field in SPEC_FIELDS) + ",s.attributes_json "
    "FROM products p LEFT JOIN product_specs s ON s.product_id=p.id WHERE p.active=1"
)
ROLE_FILTERS = {"psu": "s.wattage>0", "case": "s.supported_form_factors<>''", "cooler": "s.interface='CPU Cooler'"}
PERIPHERAL_CATEGORIES = {"monitor": "Màn hình", "keyboard": "Gaming Gear", "mouse": "Gaming Gear"}
PERIPHERAL_LABELS = {"monitor": "màn hình", "keyboard": "bàn phím", "mouse": "chuột"}
PERIPHERAL_TERMS = {
    "monitor": r"man hinh|monitor",
    "keyboard": r"ban phim|keyboard|phim(?=\s+chuot)",
    "mouse": r"chuot|mouse",
}
BUILD_ROLES = {**builder.ROLES, **PERIPHERAL_CATEGORIES}


def normalize(text):
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(char for char in text if unicodedata.category(char) != "Mn")


def _matches_peripheral(role, row):
    return row["category"] == PERIPHERAL_CATEGORIES[role] and (
        role == "monitor" or bool(re.search(rf"\b(?:{PERIPHERAL_TERMS[role]})\b", normalize(row["name"])))
    )


def _integer(minimum, maximum):
    return {"type": "integer", "minimum": minimum, "maximum": maximum}


def _object(properties, *required):
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return schema


def _ids(minimum, maximum):
    return {"type": "array", "items": PRODUCT_ID, "minItems": minimum, "maxItems": maximum}


PRODUCT_ID = _integer(1, 2**53 - 1)
MONEY = _integer(1, 10**10)
TEXT = {"type": "string", "maxLength": 120, "minLength": 1}
BOOLEAN = {"type": "boolean"}
COMPONENTS = _object({role: _integer(0, PRODUCT_ID["maximum"]) for role in BUILD_ROLES})
PERIPHERALS = {"type": "array", "items": {"type": "string", "enum": list(PERIPHERAL_CATEGORIES)},
               "minItems": 0, "maxItems": len(PERIPHERAL_CATEGORIES)}
BUILD_REQUIREMENTS = {"budget": MONEY, "use_case": TEXT, "require_gpu": BOOLEAN,
                      "ram_gb": _integer(1, 4096), "require_cooler": BOOLEAN, "peripherals": PERIPHERALS}
BUILD_SCHEMA = _object({**BUILD_REQUIREMENTS, "components": COMPONENTS, "replace_all": BOOLEAN})
STATE_SCHEMA = _object({**BUILD_SCHEMA["properties"], "rebalance_pending": BOOLEAN})
SCHEMAS = {
    "search_products": _object({
        "query": TEXT, "category": {"type": "string", "enum": services.CATEGORIES},
        "role": {"type": "string", "enum": list(BUILD_ROLES)}, "brand": TEXT,
        "min_price": MONEY, "max_price": MONEY, "use_case": TEXT, "spec_query": TEXT,
        "socket": TEXT, "memory_type": TEXT, "ram_gb": _integer(1, 4096),
        "min_capacity_gb": _integer(1, 100000), "in_stock": BOOLEAN,
        "limit": _integer(1, 5), "sort": {"type": "string", "enum": ["price_asc", "price_desc"]},
    }),
    "get_product_detail": _object({"product_id": PRODUCT_ID}, "product_id"),
    "check_inventory": _object({"product_ids": _ids(1, 8)}, "product_ids"),
    "compare_products": _object({"product_ids": _ids(2, 4)}, "product_ids"),
    "get_reviews": _object({"product_id": PRODUCT_ID, "limit": _integer(1, 5)}, "product_id"),
    "check_compatibility": BUILD_SCHEMA,
    "find_cheapest_build": _object({**BUILD_REQUIREMENTS, "change_gpu": BOOLEAN, "gpu_query": TEXT}),
    "recommend_pc_build": _object({**BUILD_REQUIREMENTS, "change_gpu": BOOLEAN, "gpu_query": TEXT,
                                   "cheapest": BOOLEAN, "keep_current_build": BOOLEAN, "rebalance": BOOLEAN}),
}
DESCRIPTIONS = {
    "search_products": "Tìm sản phẩm đang bán, mặc định còn hàng. Khi build, tìm riêng từng role; role phân biệt nguồn, case và tản. ram_gb là dung lượng RAM chính xác. use_case/spec_query lọc từ dữ liệu danh mục; nếu rỗng, thử bỏ use_case. Chọn sort=price_asc để tìm phương án tiết kiệm.",
    "get_product_detail": "Tra chi tiết, mã model, thông số, ảnh và mô tả theo ID.",
    "check_inventory": "Xác minh giá và số lượng còn hàng hiện tại cho 1–8 ID.",
    "compare_products": "So sánh giá, tồn kho và thông số có trong SQLite cho 2–4 ID khác nhau.",
    "get_reviews": "Tra số lượng, điểm trung bình và đánh giá thật gần đây theo ID.",
    "check_compatibility": "Kiểm tra cấu hình, giá, tồn kho, tổng tiền và ngân sách. components là các role và ID linh kiện; chỉ gửi role cần đổi để giữ phần còn lại, dùng ID 0 để bỏ một role hoặc replace_all=true để bắt đầu cấu hình khác. Gửi budget (VND), use_case, require_gpu và ram_gb khi khách nêu hoặc thay đổi các yêu cầu đó. Với PC chơi game có card rời, require_gpu=true.",
    "find_cheapest_build": "Tìm cấu hình có tổng giá thấp nhất bằng Python dựa trên hàng đang bán, còn kho và quy tắc PC Builder. Cấu hình luôn có tản nhiệt CPU rời. Gửi budget (VND), ram_gb chính xác, require_gpu và use_case theo yêu cầu mới. change_gpu=true để loại GPU hiện tại, gpu_query chỉ dùng nếu khách chỉ định mẫu GPU. Khi giảm ngân sách, tìm lại toàn bộ linh kiện và giữ yêu cầu RAM/GPU từ trạng thái cũ.",
    "recommend_pc_build": "Chọn cấu hình trong ngân sách theo mục đích sử dụng và thông số có trong SQLite; nếu không có cấu hình phù hợp ngân sách, trả phương án tương thích rẻ nhất. Luôn có tản nhiệt CPU rời. Gửi budget bằng VND, use_case (gaming, creator, office hoặc general), ram_gb khi khách yêu cầu đúng dung lượng, require_gpu khi khách nêu. peripherals liệt kê monitor (màn hình), keyboard (bàn phím), mouse (chuột) để tính chung vào ngân sách. Dùng keep_current_build=true khi khách chỉ muốn bổ sung thiết bị vào cấu hình đang tư vấn. change_gpu=true để đổi GPU; chỉ dùng gpu_query nếu khách nêu mẫu. Dùng cheapest=true khi khách muốn rẻ nhất.",
}
DECLARATIONS = [
    {"name": name, "description": DESCRIPTIONS[name], "parametersJsonSchema": schema}
    for name, schema in SCHEMAS.items()
]


def validate(value, schema, path="arguments"):
    kind = schema["type"]
    if kind == "object" and isinstance(value, dict):
        props = schema["properties"]
        if value.keys() - props.keys() or set(schema.get("required", ())) - value.keys():
            raise ValueError(f"{path}: thiếu trường bắt buộc hoặc có trường không được hỗ trợ.")
        for key, item in value.items():
            validate(item, props[key], f"{path}.{key}")
    elif kind == "array" and isinstance(value, list) and schema["minItems"] <= len(value) <= schema["maxItems"]:
        for item in value:
            validate(item, schema["items"], path)
        if len(set(value)) != len(value):
            raise ValueError(f"{path}: ID phải khác nhau.")
    elif kind == "integer" and type(value) is int and schema["minimum"] <= value <= schema["maximum"]:
        return
    elif kind == "boolean" and type(value) is bool:
        return
    elif kind == "string" and isinstance(value, str) and value.strip():
        value.encode("utf-8")
        if "enum" in schema and value in schema["enum"]:
            return
        if "maxLength" in schema and len(value) <= schema["maxLength"]:
            return
        raise ValueError(f"{path}: giá trị không hợp lệ.")
    else:
        raise ValueError(f"{path}: giá trị không hợp lệ.")


def conversation_state(value):
    try:
        validate(value, STATE_SCHEMA)
    except ValueError:
        return {}
    return {key: item for key, item in value.items() if key != "replace_all"}


def _json_field(value, default):
    try:
        parsed = json.loads(value or "null")
    except (ValueError, RecursionError):
        return default
    return parsed if isinstance(parsed, type(default)) else default


def product_view(row, detail=False):
    item = dict(row)
    specs = {key: item[key] for key in SPEC_FIELDS if item.get(key)}
    attrs = _json_field(item.get("attributes_json"), {})
    for key, value in list(attrs.items())[:20]:
        if key not in SPEC_FIELDS and type(value) in (str, int, bool) and value != "":
            specs[key[:60]] = value[:150] if isinstance(value, str) else value
    image = item.get("image") or ""
    image_url = "/media/products/" + quote(image) if re.fullmatch(r"[\w-][\w. -]{0,199}\.(?:jpe?g|png|webp|gif|avif)", image, re.I) else ""
    result = {key: item[key] for key in ("id", "name", "category", "price", "stock")}
    result.update(spec=item["spec"][:300], specs=specs, image_url=image_url,
                  detail_url=f"/?assistant_product={item['id']}", in_stock=item["stock"] > 0)
    if detail:
        result["description"] = item["description"][:1800]
    return result


def load_products(conn, ids, detail=False):
    if not ids:
        return []
    placeholders = ",".join("?" for _ in ids)
    by_id = {row["id"]: product_view(row, detail) for row in conn.execute(
        PRODUCT_SELECT + f" AND p.id IN ({placeholders})", ids
    )}
    return [by_id[pid] for pid in ids if pid in by_id]


def search_products(conn, *, query="", category=None, role=None, brand="", min_price=1,
                    max_price=10**10, use_case="", spec_query="", socket="", memory_type="",
                    ram_gb=None, min_capacity_gb=None, in_stock=True, limit=5, sort="price_asc"):
    if min_price > max_price or (role and category and BUILD_ROLES[role] != category):
        raise ValueError("Khoảng giá hoặc danh mục không phù hợp.")
    sql, params = PRODUCT_SELECT + " AND p.price BETWEEN ? AND ?", [min_price, max_price]
    category = BUILD_ROLES[role] if role else category
    if category:
        sql += " AND p.category=?"
        params.append(category)
    if in_stock:
        sql += " AND p.stock>0"
    if role in ROLE_FILTERS:
        sql += " AND " + ROLE_FILTERS[role]
    direction = "DESC" if sort == "price_desc" else "ASC"
    results = []
    for row in conn.execute(sql + f" ORDER BY p.price {direction}, p.id", params):
        if role in PERIPHERAL_CATEGORIES and not _matches_peripheral(role, row):
            continue
        name = normalize(f"{row['name']} {row['model'] or ''}")
        technical = normalize(" ".join(str(row[key] or "") for key in (*SPEC_FIELDS, "spec", "attributes_json")))
        context = normalize(f"{row['use_case'] or ''} {row['description']} {row['name']}")
        if not all(word in name for word in normalize(query).split()):
            continue
        if not all(word in technical for word in normalize(spec_query).split()):
            continue
        if not all(word in context for word in normalize(use_case).split()):
            continue
        if normalize(brand.strip()) not in normalize(row["brand"] or ""):
            continue
        if socket and normalize(socket.strip()) != normalize(row["socket"] or ""):
            continue
        if memory_type and normalize(memory_type.strip()) != normalize(row["memory_type"] or ""):
            continue
        ram_capacity = row["ram_gb"] or (row["capacity_gb"] if row["category"] == "RAM" else None)
        if ram_gb and ram_capacity != ram_gb:
            continue
        if min_capacity_gb and (row["capacity_gb"] or 0) < min_capacity_gb:
            continue
        results.append(product_view(row))
        if len(results) == limit:
            break
    return {"products": results}


def _selected_products(conn, ids):
    products = load_products(conn, ids)
    found = {product["id"] for product in products}
    return {"products": products, "unavailable_ids": [pid for pid in ids if pid not in found]}


def get_product_detail(conn, product_id):
    products = load_products(conn, [product_id], detail=True)
    if not products:
        raise ApiError(404, "Sản phẩm không còn được bán.")
    return {"product": products[0]}


def check_inventory(conn, product_ids):
    return _selected_products(conn, product_ids)


def compare_products(conn, product_ids):
    selected = _selected_products(conn, product_ids)
    products = selected["products"]
    fields = dict.fromkeys(key for product in products for key in product["specs"])
    rows = [{"field": key, "values": [product["specs"].get(key) for product in products]} for key in fields]
    if products and any(product["spec"] for product in products):
        rows.insert(0, {"field": "spec", "values": [product["spec"] or None for product in products]})
    return {**selected, "rows": rows}


def get_reviews(conn, product_id, limit=5):
    product = get_product_detail(conn, product_id)["product"]
    condition = "FROM reviews WHERE product_id=? AND rating BETWEEN 1 AND 5"
    stats = conn.execute("SELECT COUNT(*), AVG(rating) " + condition, (product_id,)).fetchone()
    rows = conn.execute("SELECT rating,substr(text,1,500) AS text,created_at " + condition +
                        " ORDER BY id DESC LIMIT ?", (product_id, limit)).fetchall()
    return {"product": product, "count": stats[0], "average": round(stats[1], 1) if stats[0] else None,
            "reviews": [dict(row) for row in rows]}


def _has_bundled_cooler(cpu):
    description = normalize(cpu.get("description", ""))
    return bool(re.search(r"(?:^|[.,;]\s*)kem san tan nhiet(?=\s*(?:[.,;]|$))", description))


def check_compatibility(conn, state, *, components=None, replace_all=False, **requirements):
    ids = {} if replace_all else dict(state.get("components", {}))
    ids.update(components or {})
    ids = {role: pid for role, pid in ids.items() if pid}
    if len(set(ids.values())) != len(ids):
        raise ValueError("Mỗi sản phẩm chỉ được chọn một lần trong cấu hình.")
    if not ids:
        raise ValueError("Cần ít nhất một linh kiện để kiểm tra cấu hình.")
    state = {**state, **requirements, "components": ids}
    items, unavailable = {}, []
    for role, pid in ids.items():
        try:
            if role in PERIPHERAL_CATEGORIES:
                row = conn.execute(PRODUCT_SELECT + " AND p.id=?", (pid,)).fetchone()
                if row is None:
                    raise ApiError(404, "Thiết bị ngoại vi không còn được bán.")
                if not _matches_peripheral(role, row):
                    raise ApiError(400, "Sản phẩm không đúng loại thiết bị ngoại vi.")
                items[role] = dict(row)
            else:
                items.update(builder._load_components(conn, {role: pid}))
        except ApiError as exc:
            if exc.status != 404 and (exc.status != 400 or role in (components or {})):
                raise
            unavailable.append(role)
    required = [*builder.REQUIRED]
    required.extend(role for role in ("gpu", "cooler") if state.get(f"require_{role}"))
    required.extend(state.get("peripherals", ()))
    missing = [role for role in required if role not in items]
    errors, warnings, unknown, min_psu = builder.evaluate_components(items)
    if unknown:
        warnings.append("Thiếu dữ liệu để kiểm tra: " + "; ".join(unknown) + ".")
    if unavailable:
        warnings.append("Linh kiện đã ngừng bán: " + ", ".join(unavailable) + ".")
    stock_ok = all(row["stock"] > 0 for row in items.values()) and not unavailable
    warnings.extend(f"{row['name']} hiện đã hết hàng." for row in items.values() if row["stock"] == 0)
    ram = items.get("ram", {})
    ram_capacity = ram.get("ram_gb") or ram.get("capacity_gb")
    ram_target = state.get("ram_gb")
    meets_ram = ram_capacity == ram_target if ram_target and ram_capacity else None
    if ram_target and meets_ram is not True:
        warnings.append(f"Cấu hình chưa xác nhận đáp ứng RAM {ram_target} GB.")
    pc_total = sum(row["price"] for role, row in items.items() if role in builder.ROLES)
    peripheral_total = sum(row["price"] for role, row in items.items() if role in PERIPHERAL_CATEGORIES)
    total = pc_total + peripheral_total
    budget = state.get("budget")
    if budget is not None and total > budget:
        warnings.append("Tổng giá linh kiện đã chọn vượt ngân sách.")
    cooling = None
    if "cooler" in items:
        cooling = "separate"
    elif "cpu" in items:
        cooling = "bundled" if _has_bundled_cooler(items["cpu"]) else "unconfirmed"
    compatibility = "incompatible" if errors else "insufficient_data" if missing or unknown else "compatible"
    wattage = items.get("psu", {}).get("wattage")
    return {
        "components": [{"role": role, **product_view(items[role])} for role in BUILD_ROLES if role in items],
        "budget": budget, "total_price": total, "remaining_budget": budget - total if budget is not None else None,
        "pc_total": pc_total, "peripheral_total": peripheral_total,
        "within_budget": total <= budget if budget is not None and not missing and not unavailable else None,
        "compatibility": compatibility, "missing_roles": missing, "unavailable_roles": unavailable,
        "cpu_cooling": cooling,
        "psu_wattage": wattage, "psu_headroom_watts": wattage - min_psu if wattage and not unknown else None,
        "in_stock": stock_ok, "meets_ram_requirement": meets_ram, "recommended_psu_watts": min_psu if not unknown else None,
        "errors": errors, "warnings": warnings, "state": state,
    }


BUILD_PRIORITIES = {
    "gaming": ((12, 6, 3, 2), 32, "VRAM, băng thông GPU đã công bố, CPU và SSD cho chơi game"),
    "creator": ((8, 10, 8, 4), 64, "CPU, RAM, VRAM và dung lượng lưu trữ cho đồ họa và dựng nội dung"),
    "office": ((1, 8, 6, 4), 32, "CPU, RAM và SSD cho công việc văn phòng"),
    "general": ((6, 8, 5, 3), 32, "CPU, RAM, VRAM và dung lượng SSD"),
}


def build_profile(value):
    query = normalize(value or "")
    for name, pattern in (
        ("creator", r"\b(?:creator|render|do hoa|dung phim|edit video|blender)\b"),
        ("gaming", r"\b(?:gaming|choi game|game|valorant)\b"),
        ("office", r"\b(?:office|van phong|ke toan)\b"),
    ):
        if re.search(pattern, query):
            return name
    return "general"


def _build_scores(pools, profile):
    (gpu_weight, cpu_weight, ram_weight, storage_weight), ram_cap, _ = BUILD_PRIORITIES[profile]
    scores = {}
    for row in pools.get("gpu", ()):
        attrs = _json_field(row["attributes_json"], {})
        bandwidth = attrs.get("memory_bandwidth_gbps", 0)
        bandwidth_points = min(bandwidth, 1280) // 128 if type(bandwidth) is int and bandwidth > 0 else 0
        scores[row["id"]] = gpu_weight * (2 * min(row["gpu_memory_gb"] or 0, 32) + bandwidth_points)
    for row in pools["cpu"]:
        attrs = _json_field(row["attributes_json"], {})
        match = re.match(r"\d+", str(attrs.get("cores", "")))
        cores = min(int(match[0]), 32) if match else 0
        cache_bonus = 4 if profile == "gaming" and "3d v-cache" in normalize(str(attrs.get("cache", ""))) else 0
        scores[row["id"]] = cpu_weight * (cores + cache_bonus)
    for row in pools["ram"]:
        capacity = min(row["ram_gb"] or row["capacity_gb"] or 0, ram_cap)
        scores[row["id"]] = ram_weight * (capacity // 8)
    for row in pools["storage"]:
        interface = normalize(row["interface"] or "")
        name = normalize(row["name"])
        ssd = "nvme" in interface or bool(re.search(r"\bssd\b", name))
        capacity = min(row["capacity_gb"] or 0, 2000)
        scores[row["id"]] = storage_weight * (capacity // 500 + (5 if ssd else 0))
    for row in pools.get("monitor", ()):
        attrs = _json_field(row["attributes_json"], {})
        resolution = re.fullmatch(r"(\d+)\s*[x×]\s*(\d+)", str(attrs.get("resolution", "")))
        pixels = int(resolution[1]) * int(resolution[2]) if resolution else 0
        refresh = re.match(r"\d+", str(attrs.get("refresh_rate", "")))
        refresh_points = min(int(refresh[0]), 240) // 30 if refresh else 0
        resolution_points = min(pixels // 1_000_000, 8)
        scores[row["id"]] = resolution_points * 2 + refresh_points * (2 if profile == "gaming" else 1)
    return scores


def recommend_pc_build(conn, state, *, change_gpu=False, gpu_query="", cheapest=False, keep_current_build=False,
                       rebalance=False, **requirements):
    previous_state = state
    previous = state.get("components", {})
    keep_current_build = bool(keep_current_build and not rebalance and any(role in builder.ROLES for role in previous))
    state = {**state, **requirements, "require_cooler": "cooler" in previous if keep_current_build else True}
    accessories = [role for role in PERIPHERAL_CATEGORIES if role in state.get("peripherals", ()) or role in previous]
    rebalance = bool(rebalance and previous and accessories and state.get("budget") is not None)
    if accessories or "peripherals" in state:
        state["peripherals"] = accessories
    if keep_current_build:
        state["require_gpu"] = "gpu" in previous
    elif change_gpu or gpu_query:
        state["require_gpu"] = True
    state.setdefault("require_gpu", True)
    excluded_gpu = previous.get("gpu") if change_gpu and not keep_current_build else None
    roles = ["motherboard", "cpu", "ram", "case"]
    if state["require_gpu"]:
        roles.append("gpu")
    roles.append("psu")
    if state["require_cooler"]:
        roles.append("cooler")
    roles.append("storage")
    roles.extend(accessories)

    pools = {}
    for role in roles:
        sql = PRODUCT_SELECT + " AND p.stock>0 AND p.category=?"
        if role in ROLE_FILTERS:
            sql += " AND " + ROLE_FILTERS[role]
        params = [BUILD_ROLES[role]]
        if keep_current_build and (role in builder.ROLES or role in previous):
            sql += " AND p.id=?"
            params.append(previous.get(role))
        rows = map(dict, conn.execute(sql, params))
        if role in PERIPHERAL_CATEGORIES:
            rows = [row for row in rows if _matches_peripheral(role, row)]
        if role == "ram" and state.get("ram_gb"):
            rows = [row for row in rows if (row["ram_gb"] or row["capacity_gb"]) == state["ram_gb"]]
        if role == "gpu":
            query = normalize(gpu_query).split()
            rows = [row for row in rows if row["id"] != excluded_gpu and all(
                word in normalize(f"{row['name']} {row['model'] or ''}") for word in query)]
        pools[role] = list(rows)
    budget = state.get("budget")
    profile = build_profile(state.get("use_case"))
    target = None if cheapest and not rebalance else budget
    scores = _build_scores(pools, profile) if target is not None else None
    preferred = {previous[role] for role in accessories if rebalance and role in previous}
    status, selection, minimum_price = assistant_optimizer.select_compatible(pools, target, scores, preferred)
    summary = None
    rebalance_failed = rebalance and (minimum_price is None or minimum_price > budget)
    if rebalance_failed:
        summary = check_compatibility(conn, previous_state)
        state = summary.pop("state")
        state.pop("rebalance_pending", None)
    elif selection:
        summary = check_compatibility(conn, state, components=selection, replace_all=True)
        state = summary.pop("state")
        state.pop("rebalance_pending", None)
    elif keep_current_build:
        state = previous_state
    added = [role for role in accessories if role in selection and role not in previous] if not rebalance_failed else []
    offer_rebalance = bool(keep_current_build and added and summary and summary["within_budget"] is False)
    if offer_rebalance:
        state["rebalance_pending"] = True
    missing_roles = [role for role, rows in pools.items() if not rows]
    goal = "cheapest" if target is None else "under_budget" if summary and summary["within_budget"] else "over_budget"
    return {"optimization": {"status": status, "excluded_gpu_id": excluded_gpu, "missing_roles": missing_roles,
                             "goal": goal, "minimum_price": minimum_price,
                             "kept_pc": keep_current_build or rebalance_failed, "added_peripherals": added,
                             "offer_rebalance": offer_rebalance,
                             "rebalance_outcome": ("unavailable" if rebalance_failed else "adjusted") if rebalance else None,
                             "priority": BUILD_PRIORITIES[profile][2] if goal == "under_budget" else None},
            "build_summary": summary, "state": state}


def find_cheapest_build(conn, state, **kwargs):
    return recommend_pc_build(conn, state, cheapest=True, **kwargs)


TOOLS = {
    "search_products": search_products, "get_product_detail": get_product_detail,
    "check_inventory": check_inventory, "compare_products": compare_products,
    "get_reviews": get_reviews, "check_compatibility": check_compatibility,
    "find_cheapest_build": find_cheapest_build,
    "recommend_pc_build": recommend_pc_build,
}
