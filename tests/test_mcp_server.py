from types import SimpleNamespace

import anyio
import httpx
import pytest

from mcp_server import server as mcp_server
from mcp_server.server import mcp
from mcp_server.server import _error, _validated_order_id


def test_commerce_and_order_context_mcp_tools_are_registered():
    tools = mcp._tool_manager._tools
    expected = {
        "search_restaurants",
        "get_menu",
        "get_user_preferences",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "list_orders",
        "track_order",
        "cancel_order",
    }
    assert expected.issubset(set(tools))


@pytest.mark.parametrize("status_code", [401, 403, 404, 500])
def test_mcp_http_errors_preserve_distinct_status_codes(status_code):
    response = httpx.Response(
        status_code=status_code,
        json={"detail": f"HTTP {status_code}"},
    )

    result = _error(response)

    assert result["success"] is False
    assert result["status_code"] == status_code
    assert result["error"] == {"detail": f"HTTP {status_code}"}


def test_mcp_order_id_validation_preserves_real_uuid():
    order_id = "713bf168-9ec3-4dc6-b1b5-bb14dfcf0716"
    assert _validated_order_id(order_id) == order_id
    assert _validated_order_id("not-an-order-id") is None


def test_user_preferences_mcp_tool_forwards_auth_and_omits_address(monkeypatch):
    requests = []

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "city": "Pune",
                "diet": "veg",
                "allergens": ["peanut"],
                "budget": 500,
                "address": "Private address",
            }

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, url, headers):
            requests.append((url, headers))
            return FakeResponse()

    monkeypatch.setattr(
        mcp_server.httpx,
        "AsyncClient",
        lambda **_kwargs: FakeClient(),
    )
    context = SimpleNamespace(request_context=SimpleNamespace(
        request=SimpleNamespace(headers={"authorization": "Bearer user-token"}),
    ))

    result = anyio.run(mcp_server.get_user_preferences, context)

    assert result == {
        "success": True,
        "preferences": {
            "city": "Pune",
            "diet": "veg",
            "allergens": ["peanut"],
            "budget": 500,
        },
    }
    assert requests == [(
        "http://127.0.0.1:8000/auth/me",
        {"Authorization": "Bearer user-token"},
    )]

def test_transport_security_allows_deployed_mcp_host(monkeypatch):
    monkeypatch.setenv("MCP_SERVER_URL", "https://twiggy.example.app/mcp")
    monkeypatch.setenv("VERCEL_URL", "twiggy-abc123.vercel.app")

    settings = mcp_server._transport_security()

    assert "twiggy.example.app" in settings.allowed_hosts
    assert "twiggy-abc123.vercel.app" in settings.allowed_hosts
    assert "localhost:*" in settings.allowed_hosts
    assert "evil.example" not in settings.allowed_hosts


def test_fastapi_app_serves_stateless_json_mcp_endpoint():
    from fastapi.testclient import TestClient

    from backend.main import app

    with TestClient(app, base_url="http://localhost:8000") as client:
        response = client.post(
            "/mcp",
            headers={"Accept": "application/json, text/event-stream"},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            },
        )
        rejected = client.post(
            "/mcp",
            headers={"Host": "evil.example", "Accept": "application/json, text/event-stream"},
            json={},
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert "mcp-session-id" not in response.headers
    assert response.json()["result"]["serverInfo"]["name"] == "Twiggy"
    assert rejected.status_code == 421
