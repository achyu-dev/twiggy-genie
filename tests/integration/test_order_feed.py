"""Live order updates over real HTTP, with the simulator running."""

import asyncio
import json
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI

from app import order_feed
from app.config import Settings
from app.main import create_app

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
def app(database_url: str) -> FastAPI:
    # At this speed a delivery takes about three seconds
    return create_app(Settings(database_url=database_url, simulator_speed=1000))


def new_user(url: str) -> httpx2.AsyncClient:
    token = httpx2.post(f"{url}/api/eval/token", json={"diet": "veg", "city": "Bengaluru"}).json()["token"]
    return httpx2.AsyncClient(base_url=url, headers={"Authorization": f"Bearer {token}"}, timeout=20)


async def place_order(user: httpx2.AsyncClient) -> dict[str, Any]:
    await user.put("/api/cart/items/D0005", json={"quantity": 1})
    preview = (await user.post("/api/orders/preview")).json()
    order: dict[str, Any] = (
        await user.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]})
    ).json()
    return order


async def test_every_change_is_pushed_only_to_its_owner(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(order_feed, "SECONDS_BETWEEN_SIGNS_OF_LIFE", 0.2)
    async with new_user(url) as asha, new_user(url) as ravi, asyncio.timeout(20):

        async def follow(user: httpx2.AsyncClient) -> list[list[dict[str, Any]] | None]:
            """Collect updates until an order is delivered or cancelled."""
            updates: list[list[dict[str, Any]] | None] = []
            async with user.stream("GET", "/api/orders/live") as response:
                assert response.headers["content-type"].startswith("text/event-stream")
                async for line in response.aiter_lines():
                    if line.startswith(":"):
                        updates.append(None)
                    elif line:
                        updates.append(orders := json.loads(line.removeprefix("data:")))
                        if any(order["status"] in {"DELIVERED", "CANCELLED"} for order in orders):
                            break
            return updates

        following = [asyncio.create_task(follow(user)) for user in (asha, ravi)]
        await asyncio.sleep(0.5)
        order = await place_order(asha)
        ashas = await following[0]
        assert not following[1].done()
        cancelled = await place_order(ravi)
        assert (await ravi.post(f"/api/orders/{cancelled['id']}/cancel")).status_code == 200
        ravis = await following[1]

    assert None in ashas  # a sign of life while nothing happened
    changes = [update for update in ashas if update is not None]
    assert changes[0] == []
    assert changes[1][0]["id"] == order["id"]
    statuses = [update[0]["status"] for update in changes[1:]]
    assert statuses[0] == "PLACED" and statuses[-1] == "DELIVERED"
    assert all(update[0]["id"] == cancelled["id"] for update in ravis if update)


async def test_live_orders_need_a_login(url: str) -> None:
    async with httpx2.AsyncClient(base_url=url) as visitor:
        assert (await visitor.get("/api/orders/live")).status_code == 401
