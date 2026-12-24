"""The running service with real, separate transactions, which the other tests replace with one."""

import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.config import Settings
from app.main import create_app


@pytest.fixture
def live(engine: Engine, database_url: str) -> Iterator[TestClient]:
    """Start the service, simulator included, with a user logged in. Removes what was saved afterwards."""
    # At this speed a delivery takes about a second
    app = create_app(Settings(database_url=database_url, simulator_speed=3000))
    try:
        with TestClient(app, base_url="https://testserver") as client:
            body = {"diet": "veg", "city": "Bengaluru"}
            client.headers["authorization"] = f"Bearer {client.post('/api/eval/token', json=body).json()['token']}"
            yield client
    finally:
        with engine.begin() as connection:
            connection.execute(text("TRUNCATE users CASCADE"))


def preview(client: TestClient) -> str:
    client.put("/api/cart/items/D0005", json={"quantity": 1})
    confirmation_id: str = client.post("/api/orders/preview").json()["confirmation_id"]
    return confirmation_id


def test_simultaneous_attempts_create_one_order(live: TestClient) -> None:
    body = {"confirmation_id": preview(live)}
    with ThreadPoolExecutor(8) as pool:
        responses = list(pool.map(lambda _: live.post("/api/orders", json=body), range(8)))

    assert sorted(response.status_code for response in responses) == [201] + [409] * 7
    assert {r.json()["error"]["code"] for r in responses if r.status_code == 409} == {"CONFIRMATION_USED"}
    assert len(live.get("/api/orders").json()) == 1


def test_simulator_wakes_up_and_delivers(live: TestClient) -> None:
    time.sleep(0.3)  # long enough for it to find nothing to do and go to sleep
    order = live.post("/api/orders", json={"confirmation_id": preview(live)}).json()

    deadline = time.monotonic() + 10
    while (status := live.get(f"/api/orders/{order['id']}").json()["status"]) != "DELIVERED":
        assert time.monotonic() < deadline, f"still {status}"
        time.sleep(0.1)
