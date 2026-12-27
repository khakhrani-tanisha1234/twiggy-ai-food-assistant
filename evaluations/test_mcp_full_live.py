import anyio
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    async with httpx.AsyncClient(timeout=20.0) as api:
        token_result = await api.post("http://127.0.0.1:8000/auth/eval/token", json={
            "profile_id": "mcp-live-full",
            "diet": "veg",
            "allergens": [],
            "city": "Bengaluru",
            "address": "MCP Live Address",
            "budget": 5000,
        })
        token_result.raise_for_status()
        token = token_result.json()["access_token"]

    headers = {"Authorization": f"Bearer {token}"}
    async with streamablehttp_client("http://127.0.0.1:8001/mcp", headers=headers) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            calls = [
                ("get_menu", {"restaurant_id": "R001"}),
                ("add_to_cart", {"dish_id": "D0001", "quantity": 1}),
                ("view_cart", {}),
                ("preview_order", {}),
            ]
            preview = None
            for name, arguments in calls:
                result = await session.call_tool(name, arguments)
                print(name, "isError:", result.isError)
                assert not result.isError
                if name == "preview_order":
                    preview = result.structuredContent

            confirmation_id = preview["preview"]["confirmation_id"]
            placed = await session.call_tool("place_order", {
                "confirmation_id": confirmation_id,
                "user_confirmed": True,
                "high_value_confirmed": False,
            })
            print("place_order isError:", placed.isError)
            assert not placed.isError
            order_id = placed.structuredContent["order"]["order_id"]

            tracked = await session.call_tool("track_order", {"order_id": order_id})
            print("track_order isError:", tracked.isError)
            assert not tracked.isError
            cancelled = await session.call_tool("cancel_order", {"order_id": order_id})
            print("cancel_order isError:", cancelled.isError)
            assert not cancelled.isError


if __name__ == "__main__":
    anyio.run(main)
