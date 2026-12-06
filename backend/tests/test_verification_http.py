"""核验接口的 HTTP 契约测试：不依赖 httpx，直接驱动 ASGI 应用。"""
from __future__ import annotations

import asyncio
import json

import pytest

from app.main import app
from app.services.notarize_verification import verification_service


def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    """极简 ASGI 请求器：构造 scope 并收集响应，避免额外的测试依赖。"""
    payload = b""
    headers = [(b"host", b"testserver")]
    if body is not None:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers.append((b"content-type", b"application/json"))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path.split("?")[0],
        "raw_path": path.split("?")[0].encode(),
        "query_string": path.split("?", 1)[1].encode() if "?" in path else b"",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }
    messages: list[dict] = []

    async def receive() -> dict:
        return {"type": "http.request", "body": payload, "more_body": False}

    async def send(message: dict) -> None:
        messages.append(message)

    asyncio.run(app(scope, receive, send))
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    raw = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return status, json.loads(raw.decode("utf-8")) if raw else {}


@pytest.fixture(autouse=True)
def fresh():
    verification_service.reset()
    yield
    verification_service.reset()


class TestVerificationHttp:
    def test_view_endpoint(self):
        status, d9 = call("GET", "/api/notarize-verification/deliveries/D9")
        assert status == 200
        assert d9["可办"] == ["H1"] and d9["待补"] == ["H2"]
        assert d9["哈希完整度"]["缺高度"] == 1
        assert d9["本单以外"] == ["H1"]

    def test_alias_and_direct_entrypoints_share_state(self):
        status, first = call(
            "POST", "/api/notarize/verification/deliveries/D9/hashes/H1/actions", {"action": "常规签收"})
        assert status == 200 and first["ok"]
        status, second = call(
            "POST", "/api/notarize/deliveries/D9/hashes/H1/actions", {"action": "常规签收"})
        assert status == 200 and not second["ok"]
        assert second["重复结案"] is True
        status, closures = call("GET", "/api/notarize-verification/closures")
        assert closures["total"] == 1

    def test_generic_notarize_list_untouched(self):
        status, payload = call("GET", "/api/notarize?size=5")
        assert status == 200 and payload["total"] == 3

    def test_withdraw_and_supplement_then_independent(self):
        status, first = call(
            "POST", "/api/notarize-verification/deliveries/D9/hashes/H1/actions", {"action": "常规签收"})
        assert status == 200 and first["ok"]
        status, withdrawn = call(
            "POST", "/api/notarize-verification/deliveries/D9/actions",
            {"action": "撤回", "values": {"哈希标识": "H2", "区块高度": 122}})
        assert status == 200 and withdrawn["ok"]
        receipt_no = first["回条号"]
        status, receipt = call("GET", f"/api/notarize-verification/receipts/{receipt_no}")
        assert status == 200 and receipt["区块高度"] == 120
        status, signed = call(
            "POST", "/api/notarize-verification/deliveries/D9/hashes/H2/actions",
            {"action": "独立签收", "values": {"批准编号": "AP-902"}})
        assert status == 200 and signed["ok"]
        assert signed["已受理"] and not signed["冲突"]
        status, repeated = call(
            "POST", "/api/notarize-verification/deliveries/D9/hashes/H2/actions",
            {"action": "常规签收"})
        assert status == 200 and not repeated["ok"]
        status, closures = call("GET", "/api/notarize-verification/closures")
        assert [row["入口"] for row in closures["items"]] == ["常规签收", "独立补核"]

    def test_missing_height_rejected_over_http(self):
        status, result = call(
            "POST", "/api/notarize-verification/deliveries/D9/hashes/H2/actions",
            {"action": "常规签收"})
        assert status == 200 and not result["ok"]
        assert "缺少区块高度" in result["message"]

    def test_d10_hash_does_not_mix_into_d9(self):
        status, detail = call("GET", "/api/notarize-verification/deliveries/D9/hashes/H1")
        assert status == 200
        status, cross = call("GET", "/api/notarize-verification/deliveries/D9/hashes/H1?source=D10")
        assert cross["交付单号"] == "D9"
        status, d10 = call("GET", "/api/notarize-verification/deliveries/D10/hashes/H1")
        assert d10["结案记录号"] is None
