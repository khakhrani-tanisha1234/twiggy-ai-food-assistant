import os
from typing import Any
from uuid import UUID
from urllib.parse import quote, urlparse

import httpx
from dotenv import load_dotenv
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings

load_dotenv()

LOCAL_HOSTS = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
LOCAL_ORIGINS = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]


def _transport_security() -> TransportSecuritySettings:
    # FastMCP only allows localhost Host headers when bound to 127.0.0.1, which
    # rejects requests to the deployed domain. Also allow the deployment's hosts.
    hosts = {
        os.getenv("VERCEL_URL", ""),
        os.getenv("VERCEL_BRANCH_URL", ""),
        os.getenv("VERCEL_PROJECT_PRODUCTION_URL", ""),
        urlparse(os.getenv("MCP_SERVER_URL", "")).netloc,
        *os.getenv("MCP_ALLOWED_HOSTS", "").split(","),
    }
    hosts = sorted(host.strip() for host in hosts if host and host.strip())
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[*LOCAL_HOSTS, *hosts],
        allowed_origins=[*LOCAL_ORIGINS, *(f"https://{host}" for host in hosts)],
    )


# Stateless JSON responses let any serverless instance answer any request
# without in-memory sessions or long-lived SSE streams.
mcp = FastMCP(
    "Twiggy",
    host="127.0.0.1",
    port=8001,
    stateless_http=True,
    json_response=True,
    transport_security=_transport_security(),
)
API_BASE_URL = os.getenv("COMMERCE_API_URL", "http://127.0.0.1:8000").rstrip("/")


def _authorization(ctx: Context) -> str | None:
    request = getattr(ctx.request_context, "request", None)
    return request.headers.get("authorization") if request else None


def _auth_headers(ctx: Context) -> dict[str, str]:
    authorization = _authorization(ctx)
    return {"Authorization": authorization} if authorization else {}


def _error(response: httpx.Response) -> dict[str, Any]:
    try:
        detail = response.json()
    except Exception:
        detail = response.text
    return {
        "success": False,
        "status_code": response.status_code,
        "error": detail,
    }


def _validated_order_id(order_id: str) -> str | None:
    try:
        return str(UUID(order_id))
    except (ValueError, TypeError, AttributeError):
        return None


@mcp.tool()
async def search_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
    is_open: bool | None = None,
    vegetarian: bool | None = None,
    max_price_band: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    """Search restaurants by city, cuisine, rating, availability and price band."""
    params = {
        "city": city,
        "cuisine": cuisine,
        "min_rating": min_rating,
        "is_open": is_open,
        "vegetarian": vegetarian,
        "max_price_band": max_price_band,
        "limit": limit,
        "offset": offset,
    }
    params = {key: value for key, value in params.items() if value is not None}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(f"{API_BASE_URL}/restaurants", params=params)
            response.raise_for_status()
            return {"success": True, "restaurants": response.json()}
    except httpx.HTTPStatusError as error:
        return _error(error.response)
    except httpx.RequestError:
        return {"success": False, "error": "Unable to connect to the Twiggy Commerce API."}


@mcp.tool()
async def get_menu(
    restaurant_id: str,
    ctx: Context,
    max_price: int | None = None,
) -> dict[str, Any]:
    """Get a restaurant menu, filtered by the authenticated user's diet and allergens."""
    headers = _auth_headers(ctx)
    if not headers:
        return {"success": False, "error": "Authentication required. Provide a bearer token."}
    params = {"max_price": max_price} if max_price is not None else {}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                f"{API_BASE_URL}/restaurants/{restaurant_id}/menu",
                params=params,
                headers=headers,
            )
            response.raise_for_status()
            return {"success": True, "restaurant_id": restaurant_id, "menu": response.json()}
    except httpx.HTTPStatusError as error:
        return _error(error.response)
    except httpx.RequestError:
        return {"success": False, "error": "Unable to connect to the Twiggy Commerce API."}


@mcp.tool()
async def get_user_preferences(ctx: Context) -> dict[str, Any]:
    """Get the authenticated user's food preferences, city, and budget without exposing their address."""
    headers = _auth_headers(ctx)
    if not headers:
        return {"success": False, "error": "Authentication required. Provide a bearer token."}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(f"{API_BASE_URL}/auth/me", headers=headers)
            response.raise_for_status()
            profile = response.json()
            return {
                "success": True,
                "preferences": {
                    "city": profile["city"],
                    "diet": profile["diet"],
                    "allergens": profile["allergens"],
                    "budget": profile["budget"],
                },
            }
    except httpx.HTTPStatusError as error:
        return _error(error.response)
    except httpx.RequestError:
        return {"success": False, "error": "Unable to connect to the Twiggy Commerce API."}


@mcp.tool()
async def add_to_cart(dish_id: str, ctx: Context, quantity: int = 1) -> dict[str, Any]:
    """Add a dish to the authenticated user's active cart."""
    headers = _auth_headers(ctx)
    if not headers:
        return {"success": False, "error": "Authentication required. Provide a bearer token."}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                f"{API_BASE_URL}/cart/add",
                json={"dish_id": dish_id, "quantity": quantity},
                headers=headers,
            )
            response.raise_for_status()
            return {"success": True, "cart": response.json()}
    except httpx.HTTPStatusError as error:
        return _error(error.response)
    except httpx.RequestError:
        return {"success": False, "error": "Unable to connect to the Twiggy Commerce API."}


@mcp.tool()
async def view_cart(ctx: Context) -> dict[str, Any]:
    """View the authenticated user's active cart."""
    headers = _auth_headers(ctx)
    if not headers:
        return {"success": False, "error": "Authentication required. Provide a bearer token."}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(f"{API_BASE_URL}/cart", headers=headers)
            response.raise_for_status()
            return {"success": True, "cart": response.json()}
    except httpx.HTTPStatusError as error:
        return _error(error.response)
    except httpx.RequestError:
        return {"success": False, "error": "Unable to connect to the Twiggy Commerce API."}


@mcp.tool()
async def preview_order(ctx: Context) -> dict[str, Any]:
    """Preview the authenticated user's active cart and create a short-lived confirmation ID."""
    headers = _auth_headers(ctx)
    if not headers:
        return {"success": False, "error": "Authentication required. Provide a bearer token."}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(f"{API_BASE_URL}/orders/preview", headers=headers)
            response.raise_for_status()
            return {"success": True, "preview": response.json()}
    except httpx.HTTPStatusError as error:
        return _error(error.response)
    except httpx.RequestError:
        return {"success": False, "error": "Unable to connect to the Twiggy Commerce API."}


@mcp.tool()
async def place_order(
    confirmation_id: str,
    ctx: Context,
    user_confirmed: bool = False,
    high_value_confirmed: bool = False,
    session_id: str | None = None,
) -> dict[str, Any]:
    """Place an order only after explicit confirmation and use of a valid preview confirmation ID."""
    headers = _auth_headers(ctx)
    if not headers:
        return {"success": False, "error": "Authentication required. Provide a bearer token."}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            payload = {
                "confirmation_id": confirmation_id,
                "user_confirmed": user_confirmed,
                "high_value_confirmed": high_value_confirmed,
            }
            if session_id is not None:
                payload["session_id"] = session_id
            response = await client.post(
                f"{API_BASE_URL}/orders/place",
                json=payload,
                headers=headers,
            )
            response.raise_for_status()
            return {"success": True, "order": response.json()}
    except httpx.HTTPStatusError as error:
        return _error(error.response)
    except httpx.RequestError:
        return {"success": False, "error": "Unable to connect to the Twiggy Commerce API."}


@mcp.tool()
async def list_orders(
    ctx: Context,
    session_id: str | None = None,
    status: str | None = None,
    active_only: bool = False,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    """List orders belonging to the authenticated user, optionally scoped to a Genie conversation."""
    headers = _auth_headers(ctx)
    if not headers:
        return {"success": False, "error": "Authentication required. Provide a bearer token."}
    params: dict[str, Any] = {"active_only": active_only, "limit": limit, "offset": offset}
    if session_id is not None:
        params["session_id"] = session_id
    if status is not None:
        params["status"] = status
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                f"{API_BASE_URL}/orders",
                params=params,
                headers=headers,
            )
            response.raise_for_status()
            return {"success": True, **response.json()}
    except httpx.HTTPStatusError as error:
        return _error(error.response)
    except httpx.RequestError:
        return {"success": False, "error": "Unable to connect to the Twiggy Commerce API."}


@mcp.tool()
async def track_order(order_id: str, ctx: Context) -> dict[str, Any]:
    """Track an order owned by the authenticated user."""
    headers = _auth_headers(ctx)
    if not headers:
        return {"success": False, "error": "Authentication required. Provide a bearer token."}
    validated_order_id = _validated_order_id(order_id)
    if validated_order_id is None:
        return {
            "success": False,
            "status_code": 422,
            "error": "order_id must be a valid UUID.",
        }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                f"{API_BASE_URL}/orders/{quote(validated_order_id, safe='')}/track",
                headers=headers,
            )
            response.raise_for_status()
            order = response.json()
            return {"success": True, "order_id": order["order_id"], "order": order}
    except httpx.HTTPStatusError as error:
        return _error(error.response)
    except httpx.RequestError:
        return {"success": False, "error": "Unable to connect to the Twiggy Commerce API."}


@mcp.tool()
async def cancel_order(order_id: str, ctx: Context) -> dict[str, Any]:
    """Cancel an owned order only while it is in PLACED or ACCEPTED status."""
    headers = _auth_headers(ctx)
    if not headers:
        return {"success": False, "error": "Authentication required. Provide a bearer token."}
    validated_order_id = _validated_order_id(order_id)
    if validated_order_id is None:
        return {
            "success": False,
            "status_code": 422,
            "error": "order_id must be a valid UUID.",
        }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                f"{API_BASE_URL}/orders/{quote(validated_order_id, safe='')}/cancel",
                headers=headers,
            )
            response.raise_for_status()
            return {"success": True, "order": response.json()}
    except httpx.HTTPStatusError as error:
        return _error(error.response)
    except httpx.RequestError:
        return {"success": False, "error": "Unable to connect to the Twiggy Commerce API."}


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
