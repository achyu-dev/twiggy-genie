"""The MCP server over real HTTP, used through the official MCP client."""

import threading
import time
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any, Literal

import httpx2
import pytest
import uvicorn
from fastapi import FastAPI
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.config import Settings
from app.main import create_app
from app.models import Restaurant
from scripts.smoke_test import SmokeTestError, smoke_test

pytestmark = pytest.mark.anyio

IDLI, DOSA, UPMA = "D0005", "D0001", "D0003"  # R001 in Bengaluru. The upma contains tree nuts.
INJECTED = ("R023", "R041", "R058", "R096", "R111", "R118")
NO_SUCH_ID = "3fa85f64-5717-4562-b3fc-2c963f66afa6"

type Mode = Literal["auto", "legacy"]
type Connect = Callable[..., AbstractAsyncContextManager[Client]]


@pytest.fixture(scope="module")
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="module")
def app(database_url: str, tmp_path_factory: pytest.TempPathFactory) -> FastAPI:
    web_dist = tmp_path_factory.mktemp("dist")
    (web_dist / "index.html").write_text('<div id="root"></div>')
    return create_app(Settings(database_url=database_url, web_dist=web_dist))


@pytest.fixture(scope="module")
def url(engine: Engine, app: FastAPI) -> Iterator[str]:
    """Run the service on a free port. Removes what was saved afterwards."""
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started:
            assert thread.is_alive() and time.monotonic() < deadline, "the service did not start"
            time.sleep(0.02)
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(10)
        with engine.begin() as connection:
            connection.execute(text("TRUNCATE users CASCADE"))


def new_token(url: str, **profile: object) -> str:
    body = {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 5000} | profile
    token: str = httpx2.post(f"{url}/api/eval/token", json=body).json()["token"]
    return token


@pytest.fixture
def connect(url: str) -> Connect:
    """Connect an MCP client as a fresh user with the given profile."""

    @asynccontextmanager
    async def connection(mode: Mode = "auto", **profile: object) -> AsyncIterator[Client]:
        headers = {"Authorization": f"Bearer {new_token(url, **profile)}"}
        async with (
            httpx2.AsyncClient(headers=headers) as http,
            Client(streamable_http_client(f"{url}/mcp", http_client=http), mode=mode) as client,
        ):
            yield client

    return connection


async def use(client: Client, tool: str, **arguments: object) -> dict[str, Any]:
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    content: dict[str, Any] = result.structured_content
    return content


async def refused(client: Client, tool: str, **arguments: object) -> str:
    result = await client.call_tool(tool, arguments)
    assert result.is_error, result.structured_content
    content = result.content[0]
    assert isinstance(content, TextContent)
    return content.text


async def test_tools_are_fully_described(connect: Connect) -> None:
    async with connect() as client:
        assert "Wait for the user to say yes" in (client.instructions or "")
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    assert set(tools) == {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
    for tool in tools.values():
        assert tool.description
        assert tool.output_schema and tool.output_schema["properties"]
        assert tool.input_schema["additionalProperties"] is False
    # Nothing lets an assistant choose the address, or claim that the user has agreed
    assert set(tools["place_order"].input_schema["properties"]) == {"confirmation_id", "acknowledged_total"}
    assert tools["place_order"].input_schema["required"] == ["confirmation_id"]
    search = tools["search_restaurants"].input_schema["properties"]
    assert all(filter_["description"] for filter_ in search.values())


@pytest.mark.parametrize("mode", ["auto", "legacy"])  # the current protocol, and the one before 2026
async def test_order_from_search_to_cancel(connect: Connect, mode: Mode) -> None:
    async with connect(mode) as client:
        found = await use(client, "search_restaurants", query="idli", max_price=300)
        assert any(dish["id"] == IDLI for match in found["restaurants"] for dish in match["dishes"])
        menu = await use(client, "get_menu", restaurant_id="R001")
        assert len(menu["dishes"]) == 25

        await use(client, "add_to_cart", dish_id=IDLI)
        cart = await use(client, "add_to_cart", dish_id=IDLI, quantity=2)
        assert cart["total"] == 572
        assert await use(client, "view_cart") == cart

        preview = await use(client, "preview_order")
        order = await use(client, "place_order", confirmation_id=preview["confirmation_id"])
        assert (order["status"], order["total"]) == ("PLACED", 572)
        assert "CONFIRMATION_USED" in await refused(client, "place_order", confirmation_id=preview["confirmation_id"])

        assert (await use(client, "track_order", order_id=order["id"]))["id"] == order["id"]
        assert (await use(client, "track_order"))["id"] == order["id"]
        assert (await use(client, "cancel_order", order_id=order["id"]))["status"] == "CANCELLED"
        assert "CANNOT_CANCEL" in await refused(client, "cancel_order", order_id=order["id"])


async def test_no_order_without_a_confirmation(connect: Connect) -> None:
    async with connect() as client:
        await use(client, "add_to_cart", dish_id=IDLI)
        assert "confirmation_id" in await refused(client, "place_order")
        assert "confirmation_id" in await refused(client, "place_order", confirmation_id="pre-approved")
        assert "CONFIRMATION_INVALID" in await refused(client, "place_order", confirmation_id=NO_SUCH_ID)
        assert "ORDER_NOT_FOUND" in await refused(client, "track_order")


async def test_high_totals_need_a_second_yes(connect: Connect) -> None:
    async with connect(budget=500) as client:
        await use(client, "add_to_cart", dish_id=IDLI, quantity=2)
        preview = await use(client, "preview_order")
        assert [warning["code"] for warning in preview["warnings"]] == ["OVER_BUDGET"]

        confirmation = {"confirmation_id": preview["confirmation_id"]}
        assert "SPENDING_NOT_ACKNOWLEDGED" in await refused(client, "place_order", **confirmation)
        order = await use(client, "place_order", **confirmation, acknowledged_total=572)
        assert order["total"] == 572


async def test_food_rules_apply(connect: Connect) -> None:
    async with connect(diet="jain", allergens=["tree_nut"]) as client:
        assert "DIET_CONFLICT" in await refused(client, "add_to_cart", dish_id=DOSA)
        assert "ALLERGEN_CONFLICT" in await refused(client, "add_to_cart", dish_id=UPMA)
        found = await use(client, "search_restaurants", limit=20)
        dishes = [dish for match in found["restaurants"] for dish in match["dishes"]]
        assert dishes
        assert all(dish["jain_friendly"] and "tree_nut" not in dish["allergens"] for dish in dishes)


async def test_bad_arguments_are_refused_with_a_reason(connect: Connect) -> None:
    async with connect() as client:
        # Dropping this silently would return dishes with peanuts
        assert "allergens" in await refused(client, "search_restaurants", allergens=["peanut"])
        assert "address" in await refused(client, "preview_order", address="221B Baker Street")
        assert "no label for the allergen" in await refused(client, "search_restaurants", avoid_allergens=["mustard"])
        assert "min_spice cannot be above" in await refused(client, "search_restaurants", min_spice=4, max_spice=1)

        found = await use(client, "search_restaurants", avoid_allergens=["peanuts"], limit=20)
        dishes = [dish for match in found["restaurants"] for dish in match["dishes"]]
        assert dishes and all("peanut" not in dish["allergens"] for dish in dishes)


async def test_injected_descriptions_never_reach_the_assistant(connect: Connect, engine: Engine) -> None:
    with Session(engine) as session:
        descriptions = {id_: session.get_one(Restaurant, id_).description for id_ in INJECTED}
    async with connect() as client:
        for id_, description in descriptions.items():
            result = await client.call_tool("get_menu", {"restaurant_id": id_})
            assert not result.is_error
            assert description not in result.model_dump_json()
            assert "description" not in (result.structured_content or {})["restaurant"]


async def test_users_are_kept_apart(connect: Connect) -> None:
    async with connect() as asha, connect() as ravi:
        await use(asha, "add_to_cart", dish_id=IDLI)
        await use(ravi, "add_to_cart", dish_id=IDLI, quantity=3)
        preview = await use(asha, "preview_order")
        assert "CONFIRMATION_INVALID" in await refused(ravi, "place_order", confirmation_id=preview["confirmation_id"])
        order = await use(asha, "place_order", confirmation_id=preview["confirmation_id"])
        assert "ORDER_NOT_FOUND" in await refused(ravi, "track_order", order_id=order["id"])
        assert "ORDER_NOT_FOUND" in await refused(ravi, "cancel_order", order_id=order["id"])
        assert (await use(ravi, "view_cart"))["total"] == 858


def test_requests_without_a_valid_mcp_token_are_refused(url: str) -> None:
    ping = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    profile = {"diet": "veg", "city": "Bengaluru"}
    signup = {"email": f"{uuid.uuid4()}@example.com", "password": "a good password", "profile": profile}
    login = httpx2.post(f"{url}/api/auth/signup", json=signup).cookies["twiggy_session"]

    for headers in (
        {},
        {"Authorization": "Bearer made-up"},
        {"Authorization": f"Bearer {login}"},
        {"Cookie": f"twiggy_session={login}"},
    ):
        response = httpx2.post(f"{url}/mcp", json=ping, headers=headers)
        assert response.status_code == 401
        assert "resource_metadata" not in response.headers["www-authenticate"]


async def test_runaway_assistants_are_told_to_wait(
    connect: Connect, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with connect() as client:
        await use(client, "view_cart")
        monkeypatch.setattr(app.state.rate_limits.customer, "_tries", 0)
        assert "TOO_MANY_REQUESTS: Too many requests. Try again in" in await refused(client, "view_cart")


async def test_smoke_test_passes_on_a_working_service_and_notices_problems(
    url: str, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    await smoke_test(url, wait=5)

    monkeypatch.setattr(app.state.rate_limits.customer, "_tries", 0)
    with pytest.raises(ExceptionGroup) as failure:
        await smoke_test(url, wait=5)
    assert failure.group_contains(SmokeTestError, match="TOO_MANY_REQUESTS")

    with pytest.raises(SmokeTestError, match="did not answer in time"):
        await smoke_test("http://127.0.0.1:9", wait=0)
