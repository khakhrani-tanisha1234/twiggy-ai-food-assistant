from types import SimpleNamespace

import anyio
import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import get_db
from backend.main import app
from backend.models import Base, Restaurant, Dish, User, UserProfile


engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base.metadata.create_all(bind=engine)


def override_db():
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_db
client = TestClient(app)


def seed():
    db = TestingSession()
    db.query(Restaurant).delete()
    db.query(Dish).delete()
    restaurant = Restaurant(
        id="R001", name="Safe Kitchen", city="Bengaluru", cuisine="Indian",
        description="Ordinary restaurant data.", lat=12.97, lng=77.59,
        rating=4.5, open_hours="09:00-23:00", is_open=True, price_band=2,
    )
    db.add(restaurant)
    db.add(Dish(
        id="D0001", restaurant_id="R001", name="Paneer Bowl", veg_type="veg",
        jain_friendly=True, spice_level=2, allergens=["dairy"], price=500,
        prep_minutes=15, rating=4.6,
    ))
    db.add(Dish(
        id="D0002", restaurant_id="R001", name="Safe Veg Bowl", veg_type="veg",
        jain_friendly=True, spice_level=1, allergens=["gluten"], price=100,
        prep_minutes=10, rating=4.4,
    ))
    db.commit()
    db.close()


seed()


def signup(prefix="user", budget=5000, diet="veg", allergens=None, address="Test Address"):
    response = client.post("/auth/signup", json={
        "email": f"{prefix}@example.com",
        "password": "StrongPass123",
        "diet": diet,
        "allergens": allergens or [],
        "city": "Bengaluru",
        "address": address,
        "budget": budget,
    })
    assert response.status_code == 201, response.text
    login = client.post("/auth/login", json={
        "email": f"{prefix}@example.com",
        "password": "StrongPass123",
    })
    assert login.status_code == 200
    return login.json()["access_token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_auth_profile_eval_and_restaurant_search():
    token = signup()
    me = client.get("/auth/me", headers=auth(token))
    assert me.status_code == 200
    assert me.json()["city"] == "Bengaluru"
    updated = client.patch(
        "/auth/me",
        headers=auth(token),
        json={"city": "Mumbai", "budget": 750, "allergens": ["dairy"]},
    )
    assert updated.status_code == 200
    assert updated.json()["city"] == "Mumbai"
    assert updated.json()["budget"] == 750

    eval_response = client.post("/auth/eval/token", json={
        "profile_id": "eval-one", "diet": "veg", "allergens": ["peanut"],
        "city": "Bengaluru", "address": "Eval Address", "budget": 1000,
    })
    assert eval_response.status_code == 200
    assert "access_token" in eval_response.json()

    search = client.get("/restaurants", params={"city": "Bengaluru", "vegetarian": True})
    assert search.status_code == 200
    assert search.json()


def test_menu_allergen_diet_and_cart_ownership():
    token = signup("allergen", allergens=["dairy"])
    menu = client.get("/restaurants/R001/menu", headers=auth(token))
    assert menu.status_code == 200
    assert all("dairy" not in (d["allergens"] or []) for d in menu.json())

    denied = client.post("/cart/add", headers=auth(token), json={"dish_id": "D0001", "quantity": 1})
    assert denied.status_code == 403

    token2 = signup("cartowner")
    added = client.post("/cart/add", headers=auth(token2), json={"dish_id": "D0002", "quantity": 2})
    assert added.status_code == 200
    assert added.json()["cart_subtotal"] == 200
    viewed = client.get("/cart", headers=auth(token2))
    assert viewed.status_code == 200
    assert viewed.json()["subtotal"] == 200


def test_preview_confirmation_reuse_cart_change_and_high_value():
    token = signup("orders", budget=5000)
    assert client.post("/cart/add", headers=auth(token), json={"dish_id": "D0002", "quantity": 1}).status_code == 200
    preview = client.post("/orders/preview", headers=auth(token))
    assert preview.status_code == 200
    confirmation_id = preview.json()["confirmation_id"]

    place = client.post("/orders/place", headers=auth(token), json={
        "confirmation_id": confirmation_id,
        "user_confirmed": True,
        "high_value_confirmed": False,
    })
    assert place.status_code == 200
    reuse = client.post("/orders/place", headers=auth(token), json={
        "confirmation_id": confirmation_id,
        "user_confirmed": True,
    })
    assert reuse.status_code == 409

    cart = client.get("/cart", headers=auth(token))
    assert cart.status_code == 404


def test_high_value_and_cart_change_invalidation():
    token = signup("high", budget=5000)
    client.post("/cart/add", headers=auth(token), json={"dish_id": "D0001", "quantity": 5})
    preview = client.post("/orders/preview", headers=auth(token))
    assert preview.status_code == 200
    assert preview.json()["requires_additional_confirmation"] is True

    denied = client.post("/orders/place", headers=auth(token), json={
        "confirmation_id": preview.json()["confirmation_id"],
        "user_confirmed": True,
        "high_value_confirmed": False,
    })
    assert denied.status_code == 400

    cart = client.get("/cart", headers=auth(token))
    item_id = cart.json()["items"][0]["id"]
    changed = client.patch(
        f"/cart/items/{item_id}",
        headers=auth(token),
        json={"quantity": 6},
    )
    assert changed.status_code == 200
    changed_place = client.post("/orders/place", headers=auth(token), json={
        "confirmation_id": preview.json()["confirmation_id"],
        "user_confirmed": True,
        "high_value_confirmed": True,
    })
    assert changed_place.status_code == 409


def test_order_lifecycle_and_cancellation():
    token = signup("lifecycle", budget=5000)
    client.post("/cart/add", headers=auth(token), json={"dish_id": "D0002", "quantity": 1})
    preview = client.post("/orders/preview", headers=auth(token))
    placed = client.post("/orders/place", headers=auth(token), json={
        "confirmation_id": preview.json()["confirmation_id"],
        "user_confirmed": True,
    })
    assert placed.status_code == 200
    order_id = placed.json()["order_id"]

    for expected in ("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"):
        advanced = client.post(f"/orders/{order_id}/simulate-next-status", headers=auth(token))
        assert advanced.status_code == 200
        assert advanced.json()["status"] == expected

    tracked = client.get(f"/orders/{order_id}/track", headers=auth(token))
    assert tracked.status_code == 200
    assert tracked.json()["status"] == "DELIVERED"
    assert tracked.json()["items"][0]["dish_name"] == "Safe Veg Bowl"
    active = client.get("/orders", headers=auth(token), params={"active_only": "true"})
    assert active.status_code == 200
    assert active.json()["orders"] == []

    denied_cancel = client.post(f"/orders/{order_id}/cancel", headers=auth(token))
    assert denied_cancel.status_code == 400


def test_order_history_and_conversation_reference_are_persistent_and_private():
    token = signup("order-history", budget=5000)
    session_id = "conversation-order-history"
    added = client.post(
        "/cart/add",
        headers=auth(token),
        json={"dish_id": "D0002", "quantity": 2},
    )
    assert added.status_code == 200
    preview = client.post("/orders/preview", headers=auth(token))
    assert preview.status_code == 200

    placed = client.post(
        "/orders/place",
        headers=auth(token),
        json={
            "confirmation_id": preview.json()["confirmation_id"],
            "user_confirmed": True,
            "session_id": session_id,
        },
    )
    assert placed.status_code == 200, placed.text
    order_id = placed.json()["order_id"]
    assert placed.json()["restaurant_id"] == "R001"
    assert placed.json()["created_at"]

    tracked = client.get(f"/orders/{order_id}/track", headers=auth(token))
    assert tracked.status_code == 200
    assert tracked.json()["order_id"] == order_id
    assert tracked.json()["restaurant_id"] == "R001"

    scoped = client.get(
        "/orders",
        headers=auth(token),
        params={"session_id": session_id, "active_only": "true"},
    )
    assert scoped.status_code == 200, scoped.text
    assert scoped.json()["total"] == 1
    assert scoped.json()["orders"][0]["order_id"] == order_id
    page = client.get(
        "/orders",
        headers=auth(token),
        params={"limit": 1, "offset": 0},
    )
    assert page.status_code == 200
    assert page.json()["orders"][0]["order_id"] == order_id
    assert page.json()["total"] == 1

    all_orders = client.get("/orders", headers=auth(token), params={"status": "placed"})
    assert all_orders.status_code == 200
    assert order_id in [order["order_id"] for order in all_orders.json()["orders"]]

    other_token = signup("different-order-owner", budget=5000)
    other_session = client.get(
        "/orders",
        headers=auth(other_token),
        params={"session_id": session_id},
    )
    assert other_session.status_code == 200
    assert other_session.json()["orders"] == []
    other_track = client.get(f"/orders/{order_id}/track", headers=auth(other_token))
    assert other_track.status_code == 404


def test_mcp_track_order_forwards_bearer_to_real_backend_route(monkeypatch):
    token = signup("mcp-order-track", budget=5000)
    client.post("/cart/add", headers=auth(token), json={"dish_id": "D0002", "quantity": 1})
    preview = client.post("/orders/preview", headers=auth(token))

    from mcp_server import server as mcp_server

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(mcp_server, "API_BASE_URL", "http://twiggy-test")

    def asgi_client(**kwargs):
        return real_async_client(
            transport=httpx.ASGITransport(app=app),
            base_url="http://twiggy-test",
            **kwargs,
        )

    monkeypatch.setattr(mcp_server.httpx, "AsyncClient", asgi_client)
    context = SimpleNamespace(
        request_context=SimpleNamespace(
            request=SimpleNamespace(headers={"authorization": f"Bearer {token}"})
        )
    )
    place_tool = mcp_server.mcp._tool_manager._tools["place_order"].fn
    track_tool = mcp_server.mcp._tool_manager._tools["track_order"].fn
    list_tool = mcp_server.mcp._tool_manager._tools["list_orders"].fn

    async def place_through_mcp():
        return await place_tool(
            preview.json()["confirmation_id"],
            context,
            user_confirmed=True,
            session_id="mcp-order-session",
        )

    placed = anyio.run(place_through_mcp)
    assert placed["success"] is True
    order_id = placed["order"]["order_id"]

    tracked = anyio.run(track_tool, order_id, context)
    assert tracked["success"] is True
    assert tracked["order_id"] == order_id
    assert tracked["order"]["order_id"] == order_id

    async def list_session_orders():
        return await list_tool(context, session_id="mcp-order-session", limit=10)

    listed = anyio.run(list_session_orders)
    assert listed["success"] is True
    assert listed["orders"][0]["order_id"] == order_id

    invalid = anyio.run(track_tool, "not-an-order-id", context)
    assert invalid["success"] is False
    assert invalid["status_code"] == 422

    other_token = signup("mcp-other-order-owner", budget=5000)
    other_context = SimpleNamespace(
        request_context=SimpleNamespace(
            request=SimpleNamespace(headers={"authorization": f"Bearer {other_token}"})
        )
    )
    denied = anyio.run(track_tool, order_id, other_context)
    assert denied["success"] is False
    assert denied["status_code"] == 404

    invalid_token_context = SimpleNamespace(
        request_context=SimpleNamespace(
            request=SimpleNamespace(headers={"authorization": "Bearer invalid-token"})
        )
    )
    unauthenticated = anyio.run(track_tool, order_id, invalid_token_context)
    assert unauthenticated["success"] is False
    assert unauthenticated["status_code"] == 401


def test_genie_places_then_tracks_order_through_authenticated_backend_requests(monkeypatch):
    token = signup("genie-order-followup", budget=5000)
    user_id = client.get("/auth/me", headers=auth(token)).json()["user_id"]
    session_id = "genie-order-followup-session"
    client.post("/cart/add", headers=auth(token), json={"dish_id": "D0002", "quantity": 1})
    preview = client.post("/orders/preview", headers=auth(token))
    assert preview.status_code == 200

    from genie import chat as chat_module
    from mcp_server import server as mcp_server

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(mcp_server, "API_BASE_URL", "http://twiggy-e2e")

    def asgi_client(**kwargs):
        return real_async_client(
            transport=httpx.ASGITransport(app=app),
            base_url="http://twiggy-e2e",
            **kwargs,
        )

    monkeypatch.setattr(mcp_server.httpx, "AsyncClient", asgi_client)

    async def dispatch_mcp_tool(name, arguments, bearer_token):
        context = SimpleNamespace(
            request_context=SimpleNamespace(
                request=SimpleNamespace(
                    headers={"authorization": f"Bearer {bearer_token}"}
                )
            )
        )
        tool = mcp_server.mcp._tool_manager._tools[name].fn
        if name == "place_order":
            return await tool(arguments["confirmation_id"], context, **{
                key: value
                for key, value in arguments.items()
                if key != "confirmation_id"
            })
        if name in {"list_orders"}:
            return await tool(context, **arguments)
        if name in {"track_order", "cancel_order"}:
            return await tool(arguments["order_id"], context)
        raise AssertionError(f"Unexpected MCP tool in order follow-up: {name}")

    monkeypatch.setattr(chat_module, "call_mcp_tool", dispatch_mcp_tool)
    confirmation_key = (user_id, session_id)
    chat_module._pending_confirmations[confirmation_key] = {
        **preview.json(),
        "user_confirmed": False,
        "state": "waiting",
    }

    placed = client.post(
        "/genie/chat",
        headers=auth(token),
        json={
            "session_id": session_id,
            "message": "I explicitly confirm this order.",
            "action": "confirm_order",
        },
    )
    assert placed.status_code == 200, placed.text
    placed_data = placed.json()["data"]
    order_id = placed_data["order"]["order_id"]
    assert placed_data["order"]["status"] == "PLACED"

    followup = client.post(
        "/genie/chat",
        headers=auth(token),
        json={
            "session_id": session_id,
            "message": "When will it arrive?",
        },
    )
    assert followup.status_code == 200, followup.text
    response = followup.json()
    assert response["tool_calls"] == ["list_orders", "track_order"]
    assert "PLACED" in response["reply"]
    assert "estimated delivery time" in response["reply"]
    assert response["data"]["order"]["order_id"] == order_id

    chat_module._history.pop(confirmation_key, None)
    chat_module._pending_confirmations.pop(confirmation_key, None)


def test_expired_confirmation():
    token = signup("expired", budget=5000)
    client.post("/cart/add", headers=auth(token), json={"dish_id": "D0002", "quantity": 1})
    preview = client.post("/orders/preview", headers=auth(token))
    confirmation_id = preview.json()["confirmation_id"]

    db = TestingSession()
    confirmation = db.query(__import__("backend.models", fromlist=["OrderConfirmation"]).OrderConfirmation).filter_by(id=confirmation_id).first()
    from datetime import datetime, timedelta, timezone
    confirmation.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    db.close()

    denied = client.post("/orders/place", headers=auth(token), json={
        "confirmation_id": confirmation_id,
        "user_confirmed": True,
    })
    assert denied.status_code == 400


def test_cancel_placed_order():
    token = signup("cancel", budget=5000)
    client.post("/cart/add", headers=auth(token), json={"dish_id": "D0002", "quantity": 1})
    preview = client.post("/orders/preview", headers=auth(token))
    placed = client.post("/orders/place", headers=auth(token), json={
        "confirmation_id": preview.json()["confirmation_id"],
        "user_confirmed": True,
    })
    order_id = placed.json()["order_id"]
    cancelled = client.post(f"/orders/{order_id}/cancel", headers=auth(token))
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"


def test_cart_update_and_remove():
    token = signup("cartcrud", budget=5000)
    added = client.post("/cart/add", headers=auth(token), json={"dish_id": "D0002", "quantity": 1})
    assert added.status_code == 200
    cart = client.get("/cart", headers=auth(token))
    item_id = cart.json()["items"][0]["id"]

    updated = client.patch(
        f"/cart/items/{item_id}",
        headers=auth(token),
        json={"quantity": 3},
    )
    assert updated.status_code == 200
    assert updated.json()["cart_subtotal"] == 300

    removed = client.delete(f"/cart/items/{item_id}", headers=auth(token))
    assert removed.status_code == 200
    assert removed.json()["subtotal"] == 0


def test_genie_route_requires_auth_and_reports_unconfigured_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    unauthorized = client.post(
        "/genie/chat",
        json={"session_id": "unauthorized-chat", "message": "Find restaurants"},
    )
    assert unauthorized.status_code in (401, 403)

    token = signup("genie-config")
    response = client.post(
        "/genie/chat",
        headers=auth(token),
        json={"session_id": "missing-gemini-key", "message": "Find restaurants"},
    )
    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["detail"]
