"""Past orders are remembered, and checked again before anything is suggested or repeated."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.enums import City
from app.genie import describe_memory
from app.meals import Meal
from app.models import Dish, Profile, Restaurant, User
from app.services.memory import dishes_for, past_orders

type AsUser = Callable[..., TestClient]

IDLI, UPMA, DOSA = "D0005", "D0004", "D0001"  # R001 in Bengaluru, ₹286, ₹286 with tree nuts, and ₹343


def order(client: TestClient, **quantities: int) -> str:
    client.delete("/api/cart")
    for dish_id, quantity in quantities.items():
        assert client.put(f"/api/cart/items/{dish_id}", json={"quantity": quantity}).status_code == 200
    preview = client.post("/api/orders/preview").json()
    body = {"confirmation_id": preview["confirmation_id"], "acknowledged_total": preview["total"]}
    placed = client.post("/api/orders", json=body)
    assert placed.status_code == 201, placed.text
    id_: str = placed.json()["id"]
    return id_


def usual(client: TestClient) -> dict[str, Any] | None:
    response = client.get("/api/suggestions")
    assert response.status_code == 200
    found: dict[str, Any] | None = response.json()["usual"]
    return found


def the_user(session: Session) -> User:
    return session.scalars(select(User).order_by(User.created_at.desc())).one()


def test_the_usual_is_what_was_ordered_most(as_user: AsUser) -> None:
    client = as_user()
    order(client, D0005=2)
    assert usual(client) is None  # once is not a habit
    order(client, D0001=1)
    latest = order(client, D0005=2)
    order(client, D0005=1)  # another quantity is another order
    found = usual(client)
    assert found
    assert (found["order_id"], found["times_ordered"], found["total"]) == (latest, 2, 572)
    assert found["restaurant_name"] == "Chaat Hub 1"
    assert usual(as_user()) is None  # and it belongs to one user


def test_cancelled_orders_do_not_count(as_user: AsUser) -> None:
    client = as_user()
    order(client, D0005=1)
    client.post(f"/api/orders/{order(client, D0005=1)}/cancel")
    assert usual(client) is None


def test_todays_profile_and_prices_apply(as_user: AsUser, session: Session) -> None:
    client = as_user()
    old = [order(client, D0004=1) for _ in range(2)][-1]
    assert (usual(client) or {})["total"] == 286
    session.get_one(Dish, UPMA).price = 300
    session.flush()
    assert (usual(client) or {})["total"] == 300

    session.get_one(Profile, the_user(session).id).allergens = ["tree_nut"]
    session.flush()
    assert usual(client) is None
    [remembered] = past_orders(session, the_user(session))
    assert [problem.code for problem in remembered.problems] == ["ALLERGEN_CONFLICT"]
    assert "Cannot be ordered now: Rava Upma contains tree_nut." in describe_memory([remembered])

    client.put(f"/api/cart/items/{IDLI}", json={"quantity": 1})
    refused = client.post(f"/api/orders/{old}/reorder")
    assert refused.json()["error"]["code"] == "ALLERGEN_CONFLICT"
    assert [line["dish_id"] for line in client.get("/api/cart").json()["items"]] == [IDLI]  # left as it was


def test_reorder_replaces_the_cart_and_needs_a_new_preview(as_user: AsUser, session: Session) -> None:
    client = as_user()
    old = order(client, D0005=2, D0001=1)
    client.put(f"/api/cart/items/{UPMA}", json={"quantity": 5})
    stale = client.post("/api/orders/preview").json()["confirmation_id"]

    cart = client.post(f"/api/orders/{old}/reorder").json()
    assert {line["dish_id"]: line["quantity"] for line in cart["items"]} == {IDLI: 2, DOSA: 1}
    refused = client.post("/api/orders", json={"confirmation_id": stale})
    assert refused.json()["error"]["code"] == "CONFIRMATION_INVALID"
    assert len(client.get("/api/orders").json()) == 1

    assert as_user().post(f"/api/orders/{old}/reorder").status_code == 404  # someone else's order
    session.get_one(Restaurant, "R001").is_open = False
    session.flush()
    assert client.post(f"/api/orders/{old}/reorder").json()["error"]["code"] == "RESTAURANT_CLOSED"


def test_genie_is_told_about_the_usual_first(as_user: AsUser, session: Session) -> None:
    assert describe_memory([]) == "- Nothing yet"
    client = as_user()
    for _ in range(2):
        order(client, D0005=2)
    order(client, D0001=1)
    first, second = describe_memory(past_orders(session, the_user(session))).splitlines()
    assert first.startswith(
        "- Their usual: 2 × Idli Sambar (D0005) from Chaat Hub 1, ₹572 now, ordered 2 times, last on"
    )
    assert second.startswith("- 1 × Mysore Masala Dosa (D0001) from Chaat Hub 1, ₹343 now, ordered on")


@pytest.mark.parametrize("city", list(City))
def test_every_meal_has_ideas_that_can_be_ordered(as_user: AsUser, session: Session, city: City) -> None:
    client = as_user(diet="veg", city=city.value)
    for meal in Meal:
        ideas = dishes_for(session, the_user(session), meal)
        assert 0 < len(ideas) == len(set(ideas)) <= 3
        for name in ideas:
            assert client.get("/api/restaurants", params={"query": name}).json()["total_restaurants"] > 0


def test_meal_ideas_are_safe(as_user: AsUser, session: Session) -> None:
    as_user(diet="jain", city="Pune", allergens=("dairy", "gluten"))
    snacks = dishes_for(session, the_user(session), Meal.SNACK)
    assert "Pav Bhaji" not in snacks
    assert not [name for name in dishes_for(session, the_user(session), Meal.DINNER) if "Paneer" in name]
