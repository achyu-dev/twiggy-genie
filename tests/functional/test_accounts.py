from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.enums import TokenKind
from app.errors import AppError
from app.models import Profile, Token, User
from app.security import hash_token
from app.services.accounts import authenticate

type NewClient = Callable[[], TestClient]

PROFILE: dict[str, Any] = {"diet": "veg", "allergens": ["Peanuts"], "city": "Pune", "budget": 400}
STORED_PROFILE = {**PROFILE, "allergens": ["peanut"], "address": None, "lat": None, "lng": None}


def sign_up(client: TestClient, email: str = "asha@example.com", **profile: object) -> dict[str, Any]:
    body = {"email": email, "password": "a good password", "profile": PROFILE | profile}
    response = client.post("/api/auth/signup", json=body)
    assert response.status_code == 201, response.text
    account: dict[str, Any] = response.json()
    return account


def error_code(client: TestClient, method: str, path: str, status: int, json: object = None) -> str:
    response = client.request(method, path, json=json)
    assert response.status_code == status, response.text
    code: str = response.json()["error"]["code"]
    return code


def test_sign_up_logs_in_and_saves_the_profile(client: TestClient) -> None:
    account = sign_up(client, email="Asha@Example.com")

    assert account["email"] == "asha@example.com"
    assert account["profile"] == STORED_PROFILE
    assert client.get("/api/me").json() == account


def test_session_cookie_is_out_of_reach_of_scripts_and_other_sites(client: TestClient) -> None:
    body = {"email": "a@example.com", "password": "a good password", "profile": PROFILE}
    cookie = client.post("/api/auth/signup", json=body).headers["set-cookie"].lower()

    assert "httponly" in cookie
    assert "secure" in cookie
    assert "samesite=lax" in cookie


def test_an_email_can_only_sign_up_once(client: TestClient, session: Session) -> None:
    sign_up(client)
    body = {"email": "ASHA@example.com", "password": "another password", "profile": PROFILE}

    assert error_code(client, "POST", "/api/auth/signup", 409, body) == "EMAIL_TAKEN"
    assert len(session.scalars(select(User)).all()) == 1


def test_log_in_and_out(new_client: NewClient) -> None:
    sign_up(new_client())
    client = new_client()
    assert error_code(client, "GET", "/api/me", 401) == "NOT_AUTHENTICATED"

    login = {"email": "asha@EXAMPLE.com", "password": "a good password"}
    assert client.post("/api/auth/login", json=login).status_code == 200
    assert client.get("/api/me").status_code == 200
    stolen_cookie = client.cookies["twiggy_session"]

    assert client.post("/api/auth/logout").status_code == 204
    assert error_code(client, "GET", "/api/me", 401) == "NOT_AUTHENTICATED"

    # Ended on the server too, not just forgotten by the browser
    client.cookies.set("twiggy_session", stolen_cookie)
    assert error_code(client, "GET", "/api/me", 401) == "NOT_AUTHENTICATED"


def test_wrong_password_and_unknown_email_look_the_same(client: TestClient) -> None:
    sign_up(client)
    wrong = client.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong"})
    unknown = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "wrong"})

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_logging_out_without_a_session_is_fine(client: TestClient) -> None:
    assert client.post("/api/auth/logout").status_code == 204


def test_profile_is_replaced(client: TestClient) -> None:
    sign_up(client)
    location = {"address": "FC Road", "lat": 18.5, "lng": 73.8}
    new: dict[str, object] = {"diet": "jain", "allergens": [], "city": "Pune", "budget": None, **location}

    assert client.put("/api/me/profile", json=new).json()["profile"] == new
    assert client.get("/api/me").json()["profile"] == new


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"diet": "vegan"}, "diet"),
        ({"city": "Kochi"}, "city"),
        ({"budget": 0}, "budget"),
        ({"allergens": ["sesame"]}, "sesame"),
        ({"allergens": "peanut"}, "allergens"),
        ({"lat": 18.5}, "lng"),
        ({"lat": -90, "lng": -180}, "km from Pune"),
        ({"lat": 19.076, "lng": 72.8777}, "km from Pune"),  # Mumbai
        ({"address": "   "}, "address"),
    ],
)
def test_invalid_profiles_are_refused(client: TestClient, change: dict[str, object], field: str) -> None:
    sign_up(client)
    response = client.put("/api/me/profile", json=PROFILE | change)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_REQUEST"
    assert field in response.json()["error"]["message"]
    assert client.get("/api/me").json()["profile"] == STORED_PROFILE


def test_stored_profile_with_a_bad_location_can_still_be_read_and_fixed(client: TestClient, session: Session) -> None:
    sign_up(client)
    session.execute(update(Profile).values(lat=-90, lng=-180))
    session.commit()

    assert client.get("/api/me").json()["profile"]["lat"] == -90
    assert client.put("/api/me/profile", json=PROFILE).json()["profile"] == STORED_PROFILE


def test_broken_json_is_explained(client: TestClient) -> None:
    sign_up(client)
    response = client.put(
        "/api/me/profile", content='{"diet": "veg", "city": "Pune",}', headers={"content-type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_JSON"
    assert "extra comma" in response.json()["error"]["message"]


def test_examples_in_the_docs_work_as_they_are(client: TestClient) -> None:
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    for path, schema, status in (
        ("/api/auth/signup", "SignUp", 201),
        ("/api/auth/login", "LogIn", 200),
        ("/api/eval/token", "FoodRules", 200),
    ):
        assert client.post(path, json=schemas[schema]["example"]).status_code == status, path
    assert client.put("/api/me/profile", json=schemas["ProfileInput"]["example"]).status_code == 200


def test_errors_never_repeat_the_password(client: TestClient) -> None:
    body = {"email": "a@example.com", "password": "short1!", "profile": PROFILE}
    response = client.post("/api/auth/signup", json=body)

    assert response.status_code == 422
    assert "password" in response.text
    assert "short1!" not in response.text


def test_mcp_token_is_shown_once_and_stored_hashed(client: TestClient, session: Session) -> None:
    sign_up(client)
    created = client.post("/api/tokens", json={"name": "Cursor"}).json()

    listed = client.get("/api/tokens").json()
    assert listed == [{key: created[key] for key in ("id", "name", "created_at")}]
    stored = session.scalars(select(Token).where(Token.kind == TokenKind.MCP)).one()
    assert stored.token_hash == hash_token(created["token"])
    assert authenticate(session, created["token"], TokenKind.MCP).email == "asha@example.com"


def test_revoked_mcp_token_stops_working(client: TestClient, session: Session) -> None:
    sign_up(client)
    created = client.post("/api/tokens", json={"name": "Cursor"}).json()

    assert client.delete(f"/api/tokens/{created['id']}").status_code == 204
    assert client.get("/api/tokens").json() == []
    with pytest.raises(AppError, match="Log in first"):
        authenticate(session, created["token"], TokenKind.MCP)
    assert error_code(client, "DELETE", f"/api/tokens/{created['id']}", 404) == "TOKEN_NOT_FOUND"


def test_expired_token_stops_working(client: TestClient, session: Session) -> None:
    sign_up(client)
    session.execute(update(Token).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    session.commit()

    assert error_code(client, "GET", "/api/me", 401) == "NOT_AUTHENTICATED"


def test_users_cannot_reach_each_other(new_client: NewClient) -> None:
    asha, ravi = new_client(), new_client()
    sign_up(asha)
    sign_up(ravi, email="ravi@example.com", diet="nonveg", allergens=[])
    token = asha.post("/api/tokens", json={"name": "Asha's"}).json()

    assert ravi.get("/api/me").json()["email"] == "ravi@example.com"
    assert ravi.get("/api/tokens").json() == []
    assert error_code(ravi, "DELETE", f"/api/tokens/{token['id']}", 404) == "TOKEN_NOT_FOUND"
    ravi.put("/api/me/profile", json=PROFILE | {"diet": "jain"})

    assert len(asha.get("/api/tokens").json()) == 1
    assert asha.get("/api/me").json()["profile"] == STORED_PROFILE


def test_mcp_tokens_and_logins_are_not_interchangeable(new_client: NewClient, session: Session) -> None:
    browser = new_client()
    sign_up(browser)
    mcp_token = browser.post("/api/tokens", json={"name": "Assistant"}).json()["token"]

    # An assistant must not be able to loosen the food rules that limit it
    assistant = new_client()
    assistant.cookies.set("twiggy_session", mcp_token)
    assistant.headers["authorization"] = f"Bearer {mcp_token}"
    assert error_code(assistant, "PUT", "/api/me/profile", 401, PROFILE) == "NOT_AUTHENTICATED"

    with pytest.raises(AppError):
        authenticate(session, browser.cookies["twiggy_session"], TokenKind.MCP)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/me"),
        ("PUT", "/api/me/profile"),
        ("GET", "/api/tokens"),
        ("POST", "/api/tokens"),
        ("DELETE", "/api/tokens/00000000-0000-0000-0000-000000000000"),
    ],
)
def test_account_endpoints_need_a_login(client: TestClient, method: str, path: str) -> None:
    body = {"name": "x"} if path == "/api/tokens" else PROFILE
    assert error_code(client, method, path, 401, None if method == "GET" else body) == "NOT_AUTHENTICATED"


def test_eval_token_makes_a_fresh_user_each_time(client: TestClient, session: Session) -> None:
    body = {"diet": "eggetarian", "allergens": ["shellfish", "tree_nut"], "city": "Chennai", "budget": 500}
    responses = [client.post("/api/eval/token", json=body) for _ in range(2)]
    assert [response.status_code for response in responses] == [200, 200]
    assert [set(response.json()) for response in responses] == [{"token"}, {"token"}]

    users = [authenticate(session, response.json()["token"], TokenKind.MCP) for response in responses]
    assert users[0].id != users[1].id
    profile = users[0].profile
    assert (profile.diet, profile.allergens, profile.city, profile.budget) == tuple(body.values())


def test_eval_token_works_without_optional_fields_but_not_with_unknown_allergens(client: TestClient) -> None:
    assert client.post("/api/eval/token", json={"diet": "veg", "city": "Delhi"}).status_code == 200
    body = {"diet": "veg", "city": "Delhi", "allergens": ["sesame"]}
    assert error_code(client, "POST", "/api/eval/token", 422, body) == "INVALID_REQUEST"
