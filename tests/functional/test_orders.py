"""Carts and orders over the real dataset.

R001 is an open restaurant in Bengaluru. D0005 there is Idli Sambar: ₹286, vegetarian, Jain-friendly and
without allergens. D0001 is a vegetarian dosa for ₹343, D0002 is chicken and D0003 contains tree nuts.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Confirmation, Dish, Order, OrderEvent, Restaurant
from app.services.orders import advance_due_orders

IDLI, DOSA, CHICKEN, UPMA = "D0005", "D0001", "D0002", "D0003"

type Json = dict[str, Any]
type AsUser = Callable[..., TestClient]


def ok(client: TestClient, method: str, path: str, body: Json | None = None) -> Json:
    response = client.request(method, path, json=body)
    assert response.is_success, response.text
    result: Json = response.json()
    return result


def refused(client: TestClient, method: str, path: str, body: Json | None = None) -> str:
    response = client.request(method, path, json=body)
    assert response.status_code in {404, 409}, response.text
    code: str = response.json()["error"]["code"]
    return code


def put(client: TestClient, dish: str, quantity: int = 1, **options: object) -> Json:
    return ok(client, "PUT", f"/api/cart/items/{dish}", {"quantity": quantity, **options})


def preview(client: TestClient) -> Json:
    return ok(client, "POST", "/api/orders/preview")


def place(client: TestClient, confirmation: Json, **options: object) -> Json:
    body = {"confirmation_id": confirmation["confirmation_id"], **options}
    return ok(client, "POST", "/api/orders", body)


def place_refused(client: TestClient, confirmation_id: str, **options: object) -> str:
    return refused(client, "POST", "/api/orders", {"confirmation_id": confirmation_id, **options})


def order_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Order)) or 0


# Cart


def test_add_change_and_remove(as_user: AsUser) -> None:
    client = as_user()
    assert ok(client, "GET", "/api/cart")["problems"][0]["code"] == "CART_EMPTY"

    put(client, IDLI)
    cart = put(client, DOSA, 3)
    assert [(item["dish_id"], item["quantity"], item["line_total"]) for item in cart["items"]] == [
        (DOSA, 3, 1029),
        (IDLI, 1, 286),
    ]
    assert (cart["total"], cart["restaurant_id"], cart["can_order"]) == (1315, "R001", True)

    assert put(client, DOSA, 1)["total"] == 629  # sets the quantity, does not add to it
    assert put(client, DOSA, 0)["total"] == 286
    assert ok(client, "GET", "/api/cart")["total"] == 286
    assert ok(client, "DELETE", "/api/cart")["items"] == []


def test_slowest_dish_sets_the_delivery_time(as_user: AsUser) -> None:
    client = as_user()
    travel = ok(client, "GET", "/api/restaurants/R001/menu")["restaurant"]["travel_minutes"]
    assert put(client, DOSA)["eta_minutes"] == 10 + travel
    assert put(client, IDLI)["eta_minutes"] == 30 + travel


@pytest.mark.parametrize(
    ("profile", "dish", "code"),
    [
        ({"diet": "veg"}, CHICKEN, "DIET_CONFLICT"),
        ({"diet": "jain"}, DOSA, "DIET_CONFLICT"),
        ({"allergens": ("tree_nut",)}, UPMA, "ALLERGEN_CONFLICT"),
        ({"city": "Pune"}, IDLI, "OUTSIDE_CITY"),
        ({}, "D0301", "RESTAURANT_CLOSED"),  # R013
        ({}, "D9999", "DISH_NOT_FOUND"),
    ],
)
def test_unsuitable_dishes_never_enter_the_cart(as_user: AsUser, profile: Json, dish: str, code: str) -> None:
    client = as_user(**profile)
    assert refused(client, "PUT", f"/api/cart/items/{dish}", {"quantity": 1}) == code
    assert ok(client, "GET", "/api/cart")["items"] == []


def test_cart_keeps_to_one_restaurant(as_user: AsUser) -> None:
    client = as_user()
    put(client, IDLI)
    elsewhere = "D0151"  # R007, also in Bengaluru

    assert refused(client, "PUT", f"/api/cart/items/{elsewhere}", {"quantity": 1}) == "OTHER_RESTAURANT_IN_CART"
    assert ok(client, "GET", "/api/cart")["restaurant_id"] == "R001"

    cart = put(client, elsewhere, replace_cart=True)
    assert [item["dish_id"] for item in cart["items"]] == [elsewhere]
    assert cart["restaurant_id"] == "R007"


@pytest.mark.parametrize("quantity", [-1, 51, 1.5, "many"])
def test_impossible_quantities_are_refused(as_user: AsUser, quantity: object) -> None:
    assert as_user().put(f"/api/cart/items/{IDLI}", json={"quantity": quantity}).status_code == 422


# Preview and confirmation


def test_preview_then_place(as_user: AsUser) -> None:
    client = as_user()
    put(client, IDLI, 2)
    shown = preview(client)
    assert (shown["total"], shown["warnings"], shown["address"]) == (572, [], "Bengaluru city centre")

    order = place(client, shown)
    assert (order["status"], order["total"], order["can_cancel"]) == ("PLACED", 572, True)
    assert order["items"] == shown["items"]
    assert ok(client, "GET", "/api/cart")["items"] == []
    assert ok(client, "GET", f"/api/orders/{order['id']}") == order
    assert client.get("/api/orders").json() == [order]


def test_empty_cart_cannot_be_previewed(as_user: AsUser) -> None:
    assert refused(as_user(), "POST", "/api/orders/preview") == "CART_EMPTY"


def test_no_order_without_a_real_confirmation_id(as_user: AsUser, session: Session) -> None:
    client = as_user()
    put(client, IDLI)
    assert client.post("/api/orders", json={}).status_code == 422
    assert client.post("/api/orders", json={"confirmation_id": "pre-approved"}).status_code == 422
    assert place_refused(client, str(uuid.uuid4())) == "CONFIRMATION_INVALID"
    assert order_count(session) == 0


def test_confirmation_works_once(as_user: AsUser, session: Session) -> None:
    client = as_user()
    put(client, IDLI)
    shown = preview(client)
    place(client, shown)
    put(client, IDLI)  # the very same cart again

    assert place_refused(client, shown["confirmation_id"]) == "CONFIRMATION_USED"
    assert order_count(session) == 1


def test_confirmation_expires(as_user: AsUser, session: Session) -> None:
    client = as_user()
    put(client, IDLI)
    shown = preview(client)
    lifetime = datetime.fromisoformat(shown["expires_at"]) - datetime.now(UTC)
    assert timedelta(minutes=9) < lifetime <= timedelta(minutes=10)

    session.execute(update(Confirmation).values(expires_at=datetime.now(UTC)))
    session.commit()
    assert place_refused(client, shown["confirmation_id"]) == "CONFIRMATION_EXPIRED"


def test_any_cart_change_voids_the_confirmation(as_user: AsUser) -> None:
    client = as_user()
    put(client, IDLI)
    shown = preview(client)
    put(client, IDLI, 2)
    put(client, IDLI, 1)  # changed back, but the user has not seen it since

    assert place_refused(client, shown["confirmation_id"]) == "CONFIRMATION_INVALID"


def test_only_the_latest_preview_counts(as_user: AsUser) -> None:
    client = as_user()
    put(client, IDLI)
    first, second = preview(client), preview(client)

    assert place_refused(client, first["confirmation_id"]) == "CONFIRMATION_INVALID"
    place(client, second)


def test_confirmation_belongs_to_one_user(as_user: AsUser, session: Session) -> None:
    asha, ravi = as_user(), as_user()
    put(asha, IDLI)
    put(ravi, IDLI)
    shown = preview(asha)

    assert place_refused(ravi, shown["confirmation_id"]) == "CONFIRMATION_INVALID"
    assert order_count(session) == 0
    place(asha, shown)


def test_price_change_after_the_preview_is_caught(as_user: AsUser, session: Session) -> None:
    client = as_user()
    put(client, IDLI)
    shown = preview(client)
    session.execute(update(Dish).where(Dish.id == IDLI).values(price=999))
    session.commit()

    assert place_refused(client, shown["confirmation_id"]) == "PRICE_CHANGED"


def test_food_rules_are_checked_again_when_ordering(as_user: AsUser, session: Session) -> None:
    client = as_user("jain", allergens=("soy",))
    put(client, IDLI)
    shown = preview(client)

    session.execute(update(Dish).where(Dish.id == IDLI).values(allergens=["soy"]))
    session.commit()
    assert place_refused(client, shown["confirmation_id"]) == "ALLERGEN_CONFLICT"
    assert refused(client, "POST", "/api/orders/preview") == "ALLERGEN_CONFLICT"
    cart = ok(client, "GET", "/api/cart")
    assert (cart["can_order"], [p["code"] for p in cart["problems"]]) == (False, ["ALLERGEN_CONFLICT"])
    assert put(client, IDLI, 0)["items"] == []  # and it can still be removed


def test_restaurant_closing_after_the_preview_is_caught(as_user: AsUser, session: Session) -> None:
    client = as_user()
    put(client, IDLI)
    shown = preview(client)
    session.execute(update(Restaurant).where(Restaurant.id == "R001").values(is_open=False))
    session.commit()

    assert place_refused(client, shown["confirmation_id"]) == "RESTAURANT_CLOSED"


def test_changing_the_profile_voids_the_confirmation(client: TestClient) -> None:
    profile = {"diet": "nonveg", "city": "Bengaluru", "address": "12 MG Road"}
    signup = {"email": "asha@example.com", "password": "a good password", "profile": profile}
    ok(client, "POST", "/api/auth/signup", signup)
    put(client, IDLI)
    shown = preview(client)
    assert shown["address"] == "12 MG Road"

    ok(client, "PUT", "/api/me/profile", profile | {"address": "221B Baker Street"})
    assert place_refused(client, shown["confirmation_id"]) == "CONFIRMATION_INVALID"


# Spending


@pytest.mark.parametrize(
    ("quantity", "budget", "warnings"),
    [(7, None, ["HIGH_TOTAL"]), (2, 500, ["OVER_BUDGET"]), (7, 500, ["HIGH_TOTAL", "OVER_BUDGET"])],
)
def test_high_totals_need_a_second_yes_to_the_exact_amount(
    as_user: AsUser, session: Session, quantity: int, budget: int | None, warnings: list[str]
) -> None:
    client = as_user(budget=budget)
    put(client, IDLI, quantity)
    shown = preview(client)
    assert [warning["code"] for warning in shown["warnings"]] == warnings

    for wrong in ({}, {"acknowledged_total": 0}, {"acknowledged_total": shown["total"] - 1}):
        assert place_refused(client, shown["confirmation_id"], **wrong) == "SPENDING_NOT_ACKNOWLEDGED"
    assert order_count(session) == 0

    order = place(client, shown, acknowledged_total=shown["total"])  # refusals did not use up the id
    assert order["total"] == 286 * quantity


# Lifecycle


def skip_ahead(session: Session, minutes: float) -> bool:
    """Pretend the orders were placed earlier, then let the simulator catch up at real speed."""
    earlier = timedelta(minutes=minutes)
    session.execute(
        update(Order)
        .where(Order.next_status_at.is_not(None))
        .values(placed_at=Order.placed_at - earlier, next_status_at=Order.next_status_at - earlier)
    )
    session.execute(update(OrderEvent).values(created_at=OrderEvent.created_at - earlier))
    active = advance_due_orders(session, speed=10)
    session.commit()
    return active


def test_order_moves_through_every_status(as_user: AsUser, session: Session) -> None:
    client = as_user()
    put(client, IDLI)
    order = place(client, preview(client))
    path = f"/api/orders/{order['id']}"
    simulated_minutes = order["eta_minutes"] / 10  # the default speed

    seen = []
    active = True
    for share in (0.05, 0.10, 0.15, 0.35, 0.40):  # adds up to 5%, 15%, 30%, 65% and 105% of the way
        assert active
        active = skip_ahead(session, simulated_minutes * share)
        seen.append(ok(client, "GET", path)["status"])
    assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert not active

    history = ok(client, "GET", path)["history"]
    assert [step["status"] for step in history] == seen
    assert [step["created_at"] for step in history] == sorted(step["created_at"] for step in history)


def test_orders_catch_up_after_downtime(as_user: AsUser, session: Session) -> None:
    client = as_user()
    put(client, IDLI)
    order = place(client, preview(client))
    assert skip_ahead(session, 600) is False

    result = ok(client, "GET", f"/api/orders/{order['id']}")
    assert result["status"] == "DELIVERED"
    assert len(result["history"]) == 5


@pytest.mark.parametrize(("share", "allowed"), [(0, True), (0.15, True), (0.30, False), (2, False)])
def test_cancel_only_before_preparing(as_user: AsUser, session: Session, share: float, allowed: bool) -> None:
    client = as_user()
    put(client, IDLI)
    order = place(client, preview(client))
    skip_ahead(session, order["eta_minutes"] / 10 * share)
    path = f"/api/orders/{order['id']}"
    assert ok(client, "GET", path)["can_cancel"] is allowed

    if allowed:
        assert ok(client, "POST", f"{path}/cancel")["status"] == "CANCELLED"
        assert skip_ahead(session, 600) is False
        assert ok(client, "GET", path)["status"] == "CANCELLED"  # and it stays that way
    assert refused(client, "POST", f"{path}/cancel") == "CANNOT_CANCEL"


def test_orders_and_carts_are_private(as_user: AsUser) -> None:
    asha, ravi = as_user(), as_user()
    put(asha, IDLI)
    order = place(asha, preview(asha))
    put(asha, DOSA)

    assert ok(ravi, "GET", "/api/cart")["items"] == []
    assert ravi.get("/api/orders").json() == []
    assert refused(ravi, "GET", f"/api/orders/{order['id']}") == "ORDER_NOT_FOUND"
    assert refused(ravi, "POST", f"/api/orders/{order['id']}/cancel") == "ORDER_NOT_FOUND"
    assert ok(asha, "GET", f"/api/orders/{order['id']}")["status"] == "PLACED"


def test_past_orders_keep_their_prices(as_user: AsUser, session: Session) -> None:
    client = as_user()
    put(client, IDLI)
    order = place(client, preview(client))
    session.execute(update(Dish).where(Dish.id == IDLI).values(price=1, name="Renamed"))
    session.commit()

    assert ok(client, "GET", f"/api/orders/{order['id']}")["items"] == order["items"]
