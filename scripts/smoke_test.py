"""Check that a running service works, by ordering through it: `python -m scripts.smoke_test https://example.com`.

It creates a test user and cancels the order it places, so it is safe to run against production.
"""

import argparse
import asyncio
import time
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

DISH_ID = "D0005"  # Idli Sambar in Bengaluru, which any diet allows


class SmokeTestError(Exception):
    """Something a user would notice does not work."""


def expect(condition: object, problem: str) -> None:
    """Stop with an explanation unless the condition holds."""
    if not condition:
        raise SmokeTestError(problem)


async def wait_until_up(http: httpx2.AsyncClient, seconds: float) -> None:
    """Wait for the service to answer. A free one takes about a minute to wake up."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            answer = f"status {(response := await http.get('/health')).status_code}"
            if response.status_code == 200:
                return
        except httpx2.TransportError as error:
            answer = type(error).__name__
        expect(time.monotonic() < deadline, f"/health did not answer in time ({answer})")
        await asyncio.sleep(2)


async def use(client: Client, tool: str, **arguments: object) -> dict[str, Any]:
    """Call a tool that should succeed."""
    result = await client.call_tool(tool, arguments)
    expect(not result.is_error, f"{tool} failed: {result.content}")
    content: dict[str, Any] = result.structured_content
    return content


async def order_and_cancel(client: Client) -> None:
    """Order one dish over MCP, checking the safety rules on the way."""
    tools = (await client.list_tools()).tools
    expect(len(tools) == 8, f"expected 8 tools, got {len(tools)}")
    expect((await use(client, "search_restaurants", query="idli"))["restaurants"], "search found nothing")

    refusal = await client.call_tool("add_to_cart", {"dish_id": "D0002"})  # chicken
    expect(refusal.is_error, "a vegetarian could add chicken")

    await use(client, "add_to_cart", dish_id=DISH_ID)
    preview = await use(client, "preview_order")
    order = await use(client, "place_order", confirmation_id=preview["confirmation_id"])
    expect(order["status"] == "PLACED", f"the new order is {order['status']}")
    again = await client.call_tool("place_order", {"confirmation_id": preview["confirmation_id"]})
    expect(again.is_error, "a confirmation id worked twice")
    cancelled = await use(client, "cancel_order", order_id=order["id"])
    expect(cancelled["status"] == "CANCELLED", "the order was not cancelled")


async def smoke_test(url: str, wait: float) -> None:
    """Check the health, web app, login and MCP server of the service at this address."""
    async with httpx2.AsyncClient(base_url=url, timeout=60) as http:
        await wait_until_up(http, wait)
        expect('id="root"' in (await http.get("/")).text, "the web app is missing")
        expect((await http.post("/mcp", json={})).status_code == 401, "/mcp answered without a token")

        rules = {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 1000}
        created = await http.post("/api/eval/token", json=rules)
        expect(created.status_code == 200, f"/api/eval/token answered {created.status_code}")

        http.headers["Authorization"] = f"Bearer {created.json()['token']}"
        async with Client(streamable_http_client(f"{url}/mcp", http_client=http)) as client:
            await order_and_cancel(client)


def main() -> None:
    """Run the check and explain any failure in one line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Address of the service, such as https://example.com")
    parser.add_argument("--wait", type=float, default=180, help="Seconds to wait for it to start answering")
    arguments = parser.parse_args()
    try:
        asyncio.run(smoke_test(arguments.url.rstrip("/"), arguments.wait))
    except* SmokeTestError as failures:
        raise SystemExit(f"❌ {arguments.url}: {failures.exceptions[0]}") from None
    print(f"✅ {arguments.url} works: ordered and cancelled a dish over MCP.")


if __name__ == "__main__":
    main()
