"""Rate limits over HTTP."""

from collections.abc import Callable
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.rate_limits import RateLimits

type AsUser = Callable[..., TestClient]

ASHA = {"email": "asha@example.com", "password": "a good password"}


def limits_of(client: TestClient) -> RateLimits:
    limits: RateLimits = cast("FastAPI", client.app).state.rate_limits
    return limits


def log_in(client: TestClient, email: str, password: str = "wrong") -> int:
    return client.post("/api/auth/login", json={"email": email, "password": password}).status_code


def test_password_guessing_is_stopped_without_locking_others_out(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client.post("/api/auth/signup", json=ASHA | {"profile": {"diet": "veg", "city": "Pune"}})
    monkeypatch.setattr(limits_of(client).login, "_clock", lambda: 0.0)  # never reaches the next period

    assert [log_in(client, "asha@example.com") for _ in range(10)] == [401] * 10
    refusal = client.post("/api/auth/login", json=ASHA | {"email": "ASHA@example.com"})
    assert refusal.status_code == 429  # even with the right password, and however the email is written
    assert refusal.json()["error"]["code"] == "TOO_MANY_REQUESTS"
    assert refusal.headers["retry-after"] == "300"

    assert log_in(client, "ravi@example.com") == 401
    elsewhere = TestClient(client.app, base_url="https://testserver", client=("203.0.113.7", 1234))
    assert log_in(elsewhere, ASHA["email"], ASHA["password"]) == 200


@pytest.mark.parametrize(
    ("limit", "path"),
    [("login_address", "/api/auth/login"), ("new_users", "/api/auth/signup"), ("new_users", "/api/eval/token")],
)
def test_one_address_cannot_flood(client: TestClient, monkeypatch: pytest.MonkeyPatch, limit: str, path: str) -> None:
    monkeypatch.setattr(getattr(limits_of(client), limit), "_tries", 0)
    rules = {"diet": "veg", "city": "Pune"}
    assert client.post(path, json=ASHA | rules | {"profile": rules}).status_code == 429


def test_customer_requests_are_limited_per_user(as_user: AsUser, monkeypatch: pytest.MonkeyPatch) -> None:
    asha, ravi = as_user(), as_user()
    customer = limits_of(asha).customer
    monkeypatch.setattr(customer, "_clock", lambda: 0.0)
    monkeypatch.setattr(customer, "_tries", 1)

    assert [asha.get(path).status_code for path in ("/api/cart", "/api/orders")] == [200, 429]
    assert limits_of(ravi).customer is customer
    assert ravi.get("/api/cart").status_code == 200


@pytest.mark.parametrize("limit", ["chat", "chat_address"])
def test_messages_to_genie_are_limited(as_user: AsUser, monkeypatch: pytest.MonkeyPatch, limit: str) -> None:
    user = as_user()
    monkeypatch.setattr(getattr(limits_of(user), limit), "_tries", 0)
    assert user.post("/api/chat", json={"text": "hi"}).status_code == 429


def test_visitors_behind_a_proxy_are_told_apart(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    app = cast("FastAPI", client.app)
    monkeypatch.setattr(limits_of(client).login_address, "_clock", lambda: 0.0)
    monkeypatch.setattr(limits_of(client).login_address, "_tries", 1)

    def status(address: str) -> int:
        body = {"email": "asha@example.com", "password": "wrong"}
        return client.post("/api/auth/login", json=body, headers={"X-Visitor": address}).status_code

    assert [status("1.1.1.1"), status("2.2.2.2")] == [401, 429]  # not configured, so the header is ignored
    monkeypatch.setattr(app.state.settings, "client_ip_header", "X-Visitor")
    assert [status("1.1.1.1"), status("2.2.2.2"), status("2.2.2.2")] == [401, 401, 429]
