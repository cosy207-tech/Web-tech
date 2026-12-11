"""Kiểm thử chatbot tư vấn sản phẩm."""
import io
import json
import urllib.error

import pytest
from PIL import Image

from manage import DEMO_PRODUCTS, DEMO_SPECS, import_product_specs, import_products
from server.api import assistant, assistant_tools
from .helpers import Client, Server


def test_chatbot_catalog_mode_returns_real_products(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    server = Server()
    try:
        client = Client(server)
        result = client.post("/api/assistant/chat", {"message": "Tư vấn cho tôi PC gaming"})
        assert result["provider"] == "catalog"
        assert result["answer"]
        assert result["products"]
        with server.db.read() as conn:
            names = {r[0] for r in conn.execute("SELECT name FROM products WHERE active=1")}
        assert all(p["name"] in names for p in result["products"])
    finally:
        server.stop()


def test_chatbot_rejects_empty_and_oversized_questions():
    server = Server()
    try:
        client = Client(server)
        client.post("/api/assistant/chat", {"message": " "}, status=400)
        client.post("/api/assistant/chat", {"message": "x" * 1001}, status=400)
    finally:
        server.stop()


@pytest.fixture
def shop():
    server = Server()
    try:
        yield server, Client(server)
    finally:
        server.stop()


def call(name, args, call_id=None, signature=None):
    part = {"functionCall": {"name": name, "args": args}}
    if call_id:
        part["functionCall"]["id"] = call_id
    if signature:
        part["thoughtSignature"] = signature
    return part


def mock_gemini(monkeypatch, *turns):
    requests = []
    responses = iter(turns)

    def reply(request, timeout):
        assert request.get_header("X-goog-api-key") == "test-key"
        assert request.full_url.endswith("/models/test-model:generateContent")
        assert 0 < timeout <= assistant.REQUEST_TIMEOUT
        requests.append(json.loads(request.data))
        result = next(responses)
        if isinstance(result, Exception):
            raise result
        if isinstance(result, bytes):
            return io.BytesIO(result)
        return io.BytesIO(json.dumps({"candidates": [{
            "content": {"role": "model", "parts": result},
        }]}).encode())

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "models/test-model")
    monkeypatch.setattr(assistant.urllib.request, "urlopen", reply)
    return requests


def response_parts(request):
    return [part["functionResponse"] for part in request["contents"][-1]["parts"]]


def test_gemini_function_calls_return_verified_cards_and_images(shop, monkeypatch):
    server, client = shop
    Image.new("RGB", (12, 12), "white").save(server.cfg.upload_dir / "products" / "cpu-image.jpg")
    with server.db.tx() as conn:
        conn.execute("UPDATE products SET image='cpu-image.jpg' WHERE id=126")
    search = call("search_products", {"role": "cpu", "max_price": 4_000_000}, "lookup", "opaque-signature")
    requests = mock_gemini(monkeypatch, [search], [
        call("get_product_detail", {"product_id": 126}, "detail"),
        call("check_inventory", {"product_ids": [126, 999999]}, "inventory"),
    ], [{"text": "Tìm thấy CPU còn hàng."}])
    result = client.post("/api/assistant/chat", {"message": "Có CPU dưới 4 triệu không?"})
    assert result["provider"] == "gemini"
    assert result["used_tools"] == ["search_products", "get_product_detail", "check_inventory"]
    assert len(requests[0]["tools"][0]["functionDeclarations"]) == 8
    assert len(requests[0]["contents"]) == 1
    assert requests[1]["contents"][-2]["parts"] == [search]
    assert response_parts(requests[1])[0]["id"] == "lookup"
    assert all(product["price"] <= 4_000_000 and product["stock"] > 0 for product in result["products"])
    product = result["products"][0]
    assert product["id"] == 126
    assert product["image_url"] == "/media/products/cpu-image.jpg"
    assert product["detail_url"] == "/?assistant_product=126"
    image = client.s.get(client.url + product["image_url"], timeout=5)
    assert image.status_code == 200 and image.headers["Content-Type"] == "image/jpeg"
    assert product["specs"]["socket"] == "AM4"
    detail, inventory = response_parts(requests[2])
    assert detail["response"]["product"]["description"]
    assert inventory["response"]["unavailable_ids"] == [999999]


def test_gemini_comparison_reviews_and_invalid_calls(shop, monkeypatch):
    server, client = shop
    with server.db.tx() as conn:
        user_id = conn.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
        conn.execute("INSERT INTO orders(id,user_id,name,phone,address,subtotal,discount,shipping,total,pay_method,"
                     "status,status_log,eta_from,eta_to,created_at) VALUES('TEST-REVIEW',?,'A','0','A',1,0,0,1,"
                     "'cod',4,'[]',0,0,0)", (user_id,))
        conn.execute("INSERT INTO reviews(product_id,order_id,user_id,rating,text,created_at) "
                     "VALUES(126,'TEST-REVIEW',?,4,'Đánh giá đã lưu',0)", (user_id,))
    requests = mock_gemini(monkeypatch, [
        call("compare_products", {"product_ids": [126, 105]}),
        call("get_reviews", {"product_id": 126}), call("get_reviews", {"product_id": 105}),
        call("check_inventory", {"product_ids": [True]}),
        call("compare_products", {"product_ids": [126, 126]}), call("add_to_cart", {"product_id": 126}),
    ], [{"text": "Hai CPU dùng socket khác nhau."}])
    result = client.post("/api/assistant/chat", {"message": "So sánh hai CPU và xem đánh giá"})
    rows = {item["field"]: item["values"] for item in result["comparison"]["rows"]}
    assert rows["socket"] == ["AM4", "AM5"]
    _, reviews, empty, *invalid = response_parts(requests[1])
    assert reviews["response"]["reviews"][0]["text"] == "Đánh giá đã lưu"
    assert reviews["response"]["average"] == 4
    assert empty["response"]["count"] == 0 and empty["response"]["average"] is None
    assert all("error" in item["response"] for item in invalid)
    assert "add_to_cart" not in result["used_tools"]


def test_build_totals_and_followups_use_current_catalog(shop, monkeypatch):
    server, client = shop
    # RAM 32 GB trong catalog thử nghiệm, giữ DDR4 để dùng cùng mainboard AM4.
    with server.db.tx() as conn:
        conn.execute("UPDATE product_specs SET capacity_gb=32 WHERE product_id=128")
        conn.execute("UPDATE products SET name='RAM thử nghiệm DDR4 32 GB' WHERE id=128")
    components = {"cpu": 126, "motherboard": 127, "ram": 128, "gpu": 109, "storage": 117,
                  "psu": 123, "case": 124, "cooler": 125}
    requests = mock_gemini(monkeypatch, [
        call("search_products", {"role": role, "ram_gb": 32} if role == "ram" else {"role": role})
        for role in components
    ], [call("check_inventory", {"product_ids": list(components.values())}),
        call("check_compatibility", {"components": components, "require_gpu": True,
                                     "ram_gb": 32, "use_case": "gaming"})], [{"text": "Cấu hình đã kiểm tra."}],
       [call("check_compatibility", {"components": {"gpu": 129}})], [{"text": "Đã kiểm tra GPU mới."}],
       [call("check_compatibility", {"components": {"gpu": 109, "cooler": 0}})], [{"text": "Đã tính lại tổng giá."}],
       [{"text": "Bạn muốn build cấu hình cho nhu cầu gì?"}], [{"text": "Xin chào"}])
    first = client.post("/api/assistant/chat", {"message": "Kiểm tra cấu hình gaming, ngân sách 20 triệu, RAM 32GB"})
    summary = first["build_summary"]
    assert summary["budget"] == 20_000_000
    assert summary["total_price"] == sum(part["price"] for part in summary["components"])
    assert summary["remaining_budget"] == 20_000_000 - summary["total_price"]
    assert summary["compatibility"] == "compatible"
    assert summary["within_budget"] and summary["meets_ram_requirement"]
    assert any(p["id"] == 128 for p in response_parts(requests[1])[2]["response"]["products"])
    with server.db.tx() as conn:
        conn.execute("UPDATE products SET price=price+500000, stock=0 WHERE id=129")
    history = [{"role": "user", "text": "Build PC RAM 32GB"}, {"role": "model", "text": first["answer"]}]
    second = client.post("/api/assistant/chat", {"message": "Kiểm tra GPU mới", "history": history,
                         "conversation_state": first["conversation_state"]})
    assert second["conversation_state"]["components"] == dict(components, gpu=129)
    assert not second["build_summary"]["in_stock"]
    assert not second["build_summary"]["within_budget"]
    assert second["build_summary"]["total_price"] == summary["total_price"] + 3_000_000
    assert requests[3]["contents"][0]["parts"][0]["text"] == history[0]["text"]
    third = client.post("/api/assistant/chat", {"message": "Kiểm tra lại với ngân sách 18 triệu",
                        "conversation_state": second["conversation_state"]})
    assert third["build_summary"]["budget"] == 18_000_000
    assert third["build_summary"]["remaining_budget"] == 18_000_000 - third["build_summary"]["total_price"]
    assert third["conversation_state"]["components"]["cpu"] == 126
    assert "cooler" not in third["conversation_state"]["components"]
    reset = client.post("/api/assistant/chat", {"message": "Tư vấn mới", "reset": True, "history": history,
                        "conversation_state": third["conversation_state"]})
    assert reset["conversation_state"] == {} and len(requests[-1]["contents"]) == 1
    other_customer = Client(server).post("/api/assistant/chat", {"message": "Xin chào"})
    assert other_customer["conversation_state"] == {}
    assert requests[-1]["contents"] == [{"role": "user", "parts": [{"text": "Xin chào"}]}]


def test_compatibility_distinguishes_conflicts_and_missing_specs(shop, monkeypatch):
    server, client = shop
    with server.db.tx() as conn:
        conn.execute("UPDATE product_specs SET tdp_watts=0 WHERE product_id=126")
    components = {"cpu": 126, "motherboard": 127, "ram": 128, "storage": 117, "psu": 123, "case": 124}
    requests = mock_gemini(monkeypatch, [call("check_compatibility", {"components": components})],
                          [call("check_compatibility", {"components": {"cpu": 105, "case": 0}})],
                          [{"text": "Socket không khớp, thiếu vỏ case."}])
    result = client.post("/api/assistant/chat", {"message": "Kiểm tra tương thích"})
    initial = response_parts(requests[1])[0]["response"]
    assert initial["compatibility"] == "insufficient_data"
    assert not initial["missing_roles"]
    assert result["build_summary"]["compatibility"] == "incompatible"
    assert result["build_summary"]["missing_roles"] == ["case"]
    assert any("socket" in error for error in result["build_summary"]["errors"])


@pytest.mark.parametrize("error", [TimeoutError(), b"invalid json", urllib.error.HTTPError(
    "https://example.invalid", 429, "quota", {}, io.BytesIO(b"private detail")),
    [call("search_products", {})] * (assistant.MAX_TOOL_CALLS + 1)])
def test_gemini_errors_and_tool_limit_fall_back(shop, monkeypatch, error, caplog):
    _, client = shop
    mock_gemini(monkeypatch, error)
    result = client.post("/api/assistant/chat", {"message": "Tìm CPU dưới 4 triệu"})
    assert result["provider"] == "catalog"
    assert result["products"]
    assert "private detail" not in caplog.text and "test-key" not in caplog.text


def test_chat_rate_limit_applies_before_gemini(shop, monkeypatch):
    _, client = shop
    monkeypatch.setattr(assistant, "CHAT_RATE", 1)
    requests = mock_gemini(monkeypatch, [{"text": "Xin chào"}])
    client.post("/api/assistant/chat", {"message": "Xin chào"})
    client.post("/api/assistant/chat", {"message": "Xin chào"}, status=429)
    assert len(requests) == 1


@pytest.mark.parametrize("interruption", [
    TimeoutError(), urllib.error.HTTPError("https://example.invalid", 429, "quota", {}, None),
    [call("search_products", {})] * assistant.MAX_TOOL_CALLS,
])
def test_chat_keeps_verified_build_when_gemini_cannot_finish(shop, monkeypatch, interruption):
    _, client = shop
    components = {"cpu": 126, "motherboard": 127, "ram": 128, "gpu": 109, "storage": 117,
                  "psu": 123, "case": 124}
    mock_gemini(monkeypatch, [call("check_compatibility", {"components": components})], interruption)
    result = client.post("/api/assistant/chat", {"message": "Kiểm tra cấu hình, ngân sách 20 triệu"})
    assert result["provider"] == "gemini" and result["answer_source"] == "verified_build"
    assert result["used_tools"] == ["check_compatibility"]
    assert result["conversation_state"]["components"] == components
    assert result["build_summary"]["budget"] == 20_000_000
    assert result["build_summary"]["compatibility"] == "compatible"


def test_python_optimizer_build_swap_and_lower_budget(shop, monkeypatch):
    _, client = shop
    requests = mock_gemini(monkeypatch, *([
        call("recommend_pc_build", {"budget": 10_000_000, "ram_gb": 16, "require_gpu": False,
                                     "require_cooler": False, "gpu_query": "RTX 4070"}),
    ] for _ in range(3)))
    state = {}
    for message, budget, total, gpu, excluded in (
        ("Build PC 20 triệu chơi game, RAM 32GB", 20_000_000, 25_420_000, 109, None),
        ("Đổi GPU", 20_000_000, 27_920_000, 129, 109),
        ("Giảm còn 18 triệu", 18_000_000, 25_420_000, 109, None),
    ):
        result = client.post("/api/assistant/chat", {"message": message, "conversation_state": state})
        state = result["conversation_state"]
        assert result["provider"] == "gemini" and result["answer_source"] == "python_optimizer"
        assert result["used_tools"] == ["recommend_pc_build"]
        assert state["components"]["gpu"] == gpu
        assert state["components"]["ram"] == 115
        assert state["components"]["cooler"] == 125 and state["require_cooler"] is True
        assert result["optimization"]["excluded_gpu_id"] == excluded
        summary = result["build_summary"]
        assert summary["compatibility"] == "compatible" and summary["in_stock"]
        assert summary["cpu_cooling"] == "separate"
        assert summary["budget"] == budget and summary["total_price"] == total
        assert summary["remaining_budget"] == budget - total and summary["within_budget"] is False
        assert f"{total - budget:,}".replace(",", ".") + " ₫" in result["answer"]
    assert all(request["toolConfig"]["functionCallingConfig"] == {
        "mode": "ANY", "allowedFunctionNames": ["recommend_pc_build"],
    } for request in requests)


def test_optimizer_uses_current_stock_and_preserves_psu_requirements(shop):
    server, _ = shop
    with server.db.tx() as conn:
        conn.execute("UPDATE products SET stock=0 WHERE id IN (109,129)")
    with server.db.read() as conn:
        result = assistant_tools.find_cheapest_build(conn, {}, budget=20_000_000, ram_gb=32, gpu_query="RX 7800 XT")
        assert result["state"]["components"]["gpu"] == 111
        assert result["state"]["components"]["psu"] == 130
        assert result["build_summary"]["total_price"] == 31_120_000
        unavailable = assistant_tools.find_cheapest_build(conn, {}, ram_gb=128)
        assert unavailable["build_summary"] is None
        assert unavailable["optimization"]["status"] == "no_compatible_build"
        assert unavailable["optimization"]["missing_roles"] == ["ram"]


def test_optimizer_requires_a_separate_cooler_even_when_cpu_has_bundled_cooling(shop):
    server, _ = shop
    with server.db.read() as conn:
        result = assistant_tools.find_cheapest_build(conn, {}, budget=20_000_000, ram_gb=32)
        assert result["state"]["components"]["cooler"] == 125
        assert result["build_summary"]["cpu_cooling"] == "separate"
        assert result["build_summary"]["total_price"] == 25_420_000
    with server.db.tx() as conn:
        conn.execute("UPDATE products SET stock=0 WHERE id IN (125,132)")
    with server.db.read() as conn:
        result = assistant_tools.find_cheapest_build(conn, {}, budget=20_000_000, ram_gb=32)
        assert result["optimization"]["status"] == "no_compatible_build"
        assert result["optimization"]["missing_roles"] == ["cooler"]
        assert result["build_summary"] is None


@pytest.mark.parametrize("recover", [True, False])
def test_optimizer_recovers_or_runs_locally_after_gemini_503(shop, monkeypatch, recover):
    _, client = shop
    def unavailable():
        return urllib.error.HTTPError("https://example.invalid", 503, "unavailable", {}, None)

    retry = [call("recommend_pc_build", {})] if recover else unavailable()
    requests = mock_gemini(monkeypatch, unavailable(), retry)
    result = client.post("/api/assistant/chat", {"message": "Tư vấn cấu hình PC 20 triệu chơi game, RAM 32GB"})
    assert len(requests) == 2
    assert result["provider"] == ("gemini" if recover else "catalog")
    assert result["answer_source"] == "python_optimizer"
    assert result["used_tools"] == ["recommend_pc_build"]
    assert result["build_summary"]["total_price"] == 25_420_000


def test_build_advice_respects_arbitrary_budgets_and_explicit_cheapest(shop, monkeypatch):
    server, client = shop
    added, changed = import_products(server.db, DEMO_PRODUCTS, update=False)
    assert (added, changed) == (13, 0)
    assert import_product_specs(server.db, DEMO_SPECS) == 13
    requests = mock_gemini(monkeypatch, *([[call("recommend_pc_build", {})]] * 6))
    cases = [
        ("16,2 triệu", 16_200_000), ("20 triệu", 20_000_000), ("27tr3", 27_300_000),
        ("34.750.000 đồng", 34_750_000), ("50 triệu", 50_000_000),
    ]
    gpu_at_budget = {}
    for expression, budget in cases:
        result = client.post("/api/assistant/chat", {"message": f"Tư vấn cấu hình PC {expression} chơi game, RAM 32GB"})
        assert result["used_tools"] == ["recommend_pc_build"]
        summary = result["build_summary"]
        assert summary["budget"] == budget
        assert summary["compatibility"] == "compatible" and summary["in_stock"]
        assert summary["meets_ram_requirement"] and summary["cpu_cooling"] == "separate"
        assert summary["remaining_budget"] == budget - summary["total_price"]
        if budget < 20_000_000:
            assert result["optimization"]["goal"] == "over_budget"
            assert result["optimization"]["minimum_price"] == summary["total_price"]
        else:
            assert summary["total_price"] <= budget and summary["within_budget"]
            assert result["optimization"]["goal"] == "under_budget"
            gpu_at_budget[budget] = next(card["specs"]["gpu_memory_gb"] for card in summary["components"] if card["role"] == "gpu")
    assert gpu_at_budget[50_000_000] > gpu_at_budget[20_000_000]
    cheap = client.post("/api/assistant/chat", {"message": "Tư vấn cấu hình PC rẻ nhất trong 50 triệu, RAM 32GB"})
    assert cheap["optimization"]["goal"] == "cheapest"
    assert cheap["build_summary"]["total_price"] == cheap["optimization"]["minimum_price"]
    assert len(requests) == 6


def test_build_with_peripherals_and_add_to_existing_configuration(shop, monkeypatch):
    _, client = shop
    requests = mock_gemini(monkeypatch, *([[call("recommend_pc_build", {})]] * 5))
    bundled = client.post("/api/assistant/chat", {
        "message": "Build PC 30 triệu chơi game kèm màn hình, bàn phím chuột",
    })
    peripheral_roles = {"monitor", "keyboard", "mouse"}
    summary = bundled["build_summary"]
    assert peripheral_roles <= set(bundled["conversation_state"]["components"])
    assert set(bundled["conversation_state"]["peripherals"]) == peripheral_roles
    assert summary["total_price"] == sum(product["price"] for product in summary["components"])
    assert summary["peripheral_total"] == sum(product["price"] for product in summary["components"]
                                             if product["role"] in peripheral_roles)
    assert summary["pc_total"] + summary["peripheral_total"] == summary["total_price"]
    assert summary["budget"] == 30_000_000 and summary["within_budget"]
    assert summary["compatibility"] == "compatible" and summary["in_stock"]

    original = client.post("/api/assistant/chat", {"message": "Build PC 20 triệu chơi game"})
    original_ids = original["conversation_state"]["components"]
    original_total = original["build_summary"]["total_price"]
    monitor = client.post("/api/assistant/chat", {"message": "Thêm màn hình", "conversation_state": original["conversation_state"]})
    state = monitor["conversation_state"]
    assert state["components"] == {**original_ids, "monitor": 119}
    assert monitor["optimization"]["added_peripherals"] == ["monitor"]
    assert monitor["build_summary"]["total_price"] == original_total + 2_190_000
    assert not monitor["build_summary"]["within_budget"]
    assert "giữ nguyên bộ máy" in monitor["answer"]

    complete = client.post("/api/assistant/chat", {"message": "Thêm bàn phím và chuột", "conversation_state": state})
    complete_ids = complete["conversation_state"]["components"]
    assert complete_ids == {**state["components"], "keyboard": 138, "mouse": 121}
    assert complete["optimization"]["added_peripherals"] == ["keyboard", "mouse"]
    assert complete["build_summary"]["pc_total"] == original_total
    assert complete["build_summary"]["peripheral_total"] == 2_190_000 + 1_790_000 + 390_000
    assert complete["build_summary"]["remaining_budget"] == 20_000_000 - complete["build_summary"]["total_price"]

    duplicate = client.post("/api/assistant/chat", {"message": "Thêm màn hình", "conversation_state": complete["conversation_state"]})
    assert duplicate["conversation_state"]["components"] == complete_ids
    assert duplicate["build_summary"]["total_price"] == complete["build_summary"]["total_price"]
    assert "đã có thiết bị" in duplicate["answer"]
    assert len(requests) == 5


def test_peripheral_fallback_preserves_build_when_item_is_unavailable(shop, monkeypatch):
    server, client = shop
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    first = client.post("/api/assistant/chat", {"message": "Build cấu hình 30 triệu có kèm màn hình"})
    assert first["provider"] == "catalog" and "monitor" in first["conversation_state"]["components"]
    with server.db.tx() as conn:
        conn.execute("UPDATE products SET stock=0 WHERE id IN (120,138)")
    failed = client.post("/api/assistant/chat", {
        "message": "Thêm bàn phím", "conversation_state": first["conversation_state"],
    })
    assert failed["build_summary"] is None and failed["optimization"]["missing_roles"] == ["keyboard"]
    assert "thiếu bàn phím" in failed["answer"]
    assert failed["conversation_state"] == first["conversation_state"]


def test_offer_to_rebalance_and_keep_original_budget_after_confirmation(shop, monkeypatch):
    server, client = shop
    import_products(server.db, DEMO_PRODUCTS, update=False)
    import_product_specs(server.db, DEMO_SPECS)
    requests = mock_gemini(monkeypatch, *([[call("recommend_pc_build", {})]] * 3))
    first = client.post("/api/assistant/chat", {"message": "Build PC 23 triệu chơi game, RAM 32GB"})
    with_accessories = client.post("/api/assistant/chat", {"message": "Thêm màn hình, bàn phím và chuột",
                                 "conversation_state": first["conversation_state"]})
    state = with_accessories["conversation_state"]
    assert state["rebalance_pending"] is True
    assert with_accessories["quick_actions"] == assistant.REBALANCE_ACTIONS
    assert with_accessories["build_summary"]["pc_total"] == first["build_summary"]["total_price"]
    confirmed = client.post("/api/assistant/chat", {"message": "Đồng ý", "conversation_state": state})
    assert confirmed["optimization"]["rebalance_outcome"] == "adjusted"
    assert confirmed["build_summary"]["budget"] == 23_000_000
    assert confirmed["build_summary"]["total_price"] == 22_790_000
    assert confirmed["build_summary"]["within_budget"]
    for role in assistant_tools.PERIPHERAL_CATEGORIES:
        assert confirmed["conversation_state"]["components"][role] == state["components"][role]
    assert not confirmed["quick_actions"] and "rebalance_pending" not in confirmed["conversation_state"]
    assert len(requests) == 3


def test_rebalance_infeasible_and_decline_preserve_selection(shop, monkeypatch):
    server, client = shop
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    import_products(server.db, DEMO_PRODUCTS, update=False)
    import_product_specs(server.db, DEMO_SPECS)
    first = client.post("/api/assistant/chat", {"message": "Build PC 20 triệu chơi game, RAM 32GB"})
    added = client.post("/api/assistant/chat", {"message": "Thêm màn hình, bàn phím và chuột",
                        "conversation_state": first["conversation_state"]})
    state = added["conversation_state"]
    assert added["quick_actions"] == assistant.REBALANCE_ACTIONS
    declined = client.post("/api/assistant/chat", {"message": "Giữ cấu hình hiện tại", "conversation_state": state})
    assert declined["conversation_state"]["components"] == state["components"]
    assert "rebalance_pending" not in declined["conversation_state"]

    failed = client.post("/api/assistant/chat", {"message": "Cân lại cấu hình", "conversation_state": state})
    assert failed["optimization"]["rebalance_outcome"] == "unavailable"
    assert failed["optimization"]["minimum_price"] == 22_790_000
    assert failed["conversation_state"]["components"] == state["components"]
    assert failed["build_summary"]["total_price"] == added["build_summary"]["total_price"]
    assert "2.790.000 ₫" in failed["answer"] and not failed["quick_actions"]


def test_psu_headroom_preference_respects_budget_and_gpu(shop):
    server, _ = shop
    import_products(server.db, DEMO_PRODUCTS, update=False)
    import_product_specs(server.db, DEMO_SPECS)
    with server.db.read() as conn:
        values = []
        for budget, gpu in ((23_220_000, "RTX 4060 Ti"), (23_450_000, "RTX 4060 Ti"), (50_000_000, "RX 7900 XTX")):
            result = assistant_tools.recommend_pc_build(conn, {}, budget=budget, ram_gb=32, gpu_query=gpu)
            summary = result["build_summary"]
            assert summary["within_budget"] and summary["compatibility"] == "compatible"
            assert summary["psu_headroom_watts"] == summary["psu_wattage"] - summary["recommended_psu_watts"]
            values.append(summary["psu_wattage"])
    assert values == [650, 750, 850]
