import anyio
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    async with streamablehttp_client("http://127.0.0.1:8001/mcp") as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = [tool.name for tool in tools.tools]
            print(names)
            assert len(set(names)) == 8
            result = await session.call_tool(
                "search_restaurants",
                {"city": "Bengaluru", "limit": 3},
            )
            print("search_restaurants isError:", result.isError)
            assert not result.isError


if __name__ == "__main__":
    anyio.run(main)
