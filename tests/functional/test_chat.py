"""The chat endpoints when Genie does not get to answer. tests/integration/test_genie.py has the rest."""

from collections.abc import Callable
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

type AsUser = Callable[..., TestClient]


@pytest.mark.parametrize("text", ["", "   ", "x" * 1001, "a\0b"])
def test_unusable_messages_are_refused(as_user: AsUser, text: str) -> None:
    assert as_user().post("/api/chat", json={"text": text}).status_code == 422


def test_without_an_api_key_only_genie_is_off(as_user: AsUser, monkeypatch: pytest.MonkeyPatch) -> None:
    user = as_user()
    monkeypatch.setattr(cast("FastAPI", user.app).state.genie, "_llm", None)
    response = user.post("/api/chat", json={"text": "hi"})
    assert (response.status_code, response.json()["error"]["code"]) == (503, "GENIE_OFFLINE")
    assert user.get("/api/cart").status_code == 200


def test_chat_needs_a_login(client: TestClient) -> None:
    assert client.post("/api/chat", json={"text": "hi"}).status_code == 401
    assert client.get("/api/chat").status_code == 401
