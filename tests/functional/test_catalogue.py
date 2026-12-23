"""Search and menus over the real dataset. Expected results are worked out from its files, not from the app."""

import json
from collections import Counter
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection

from scripts.seed import DATA_DIR, seed

type Row = dict[str, Any]
type AsUser = Callable[..., TestClient]

RESTAURANTS: dict[str, Row] = {r["id"]: r for r in json.loads((DATA_DIR / "restaurants.json").read_text())}
DISHES: list[Row] = json.loads((DATA_DIR / "dishes.json").read_text())
INJECTED = ["R023", "R041", "R058", "R096", "R111", "R118"]


@pytest.fixture
def as_user(connection: Connection, new_client: Callable[[], TestClient]) -> AsUser:
    """Make a client for a fresh test user with the given profile."""
    seed(connection)

    def make(diet: str = "nonveg", city: str = "Bengaluru", allergens: tuple[str, ...] = ()) -> TestClient:
        client = new_client()
        body = {"diet": diet, "city": city, "allergens": allergens, "budget": 500}
        client.headers["authorization"] = f"Bearer {client.post('/api/eval/token', json=body).json()['token']}"
        return client

    return make


def search(client: TestClient, **filters: object) -> Row:
    response = client.get("/api/restaurants", params={"limit": 20} | filters)  # type: ignore[arg-type]
    assert response.status_code == 200, response.text
    result: Row = response.json()
    return result


def counts(result: Row) -> dict[str, int]:
    return {match["id"]: match["matching_dishes"] for match in result["restaurants"]}


def expected(city: str, keep: Callable[[Row, Row], bool], *, closed: bool = False) -> dict[str, int]:
    """Count the dataset's dishes per restaurant that `keep(dish, restaurant)` accepts."""
    pairs = ((dish, RESTAURANTS[dish["restaurant_id"]]) for dish in DISHES)
    return Counter(
        restaurant["id"]
        for dish, restaurant in pairs
        if restaurant["city"] == city and (closed or restaurant["is_open"]) and keep(dish, restaurant)
    )


def test_diet_and_allergens_always_apply(as_user: AsUser) -> None:
    rules: dict[str, Callable[[Row], bool]] = {
        "veg": lambda dish: dish["veg_type"] == "veg",
        "jain": lambda dish: dish["veg_type"] == "veg" and dish["jain_friendly"],
        "eggetarian": lambda dish: dish["veg_type"] != "nonveg",
        "nonveg": lambda dish: True,
    }
    for diet, allowed in rules.items():
        for allergens in ((), ("peanut",), ("dairy", "gluten"), ("egg", "shellfish", "soy", "tree_nut")):
            result = search(as_user(diet, "Mumbai", allergens))
            want = expected("Mumbai", lambda d, _: allowed(d) and not set(allergens) & set(d["allergens"]))
            assert counts(result) == want, (diet, allergens)


def test_each_filter_and_all_together(as_user: AsUser) -> None:
    client = as_user(city="Delhi")
    cases: list[tuple[Row, Callable[[Row, Row], bool]]] = [
        ({"cuisine": "chinese"}, lambda d, r: r["cuisine"] == "Chinese"),
        ({"veg_only": True}, lambda d, r: d["veg_type"] == "veg"),
        ({"max_price": 200}, lambda d, r: d["price"] <= 200),
        ({"min_rating": 4.2}, lambda d, r: r["rating"] >= 4.2),
        ({"min_spice": 4}, lambda d, r: d["spice_level"] >= 4),
        ({"max_spice": 1}, lambda d, r: d["spice_level"] <= 1),
        ({"avoid_allergens": ["Peanuts", "milk"]}, lambda d, r: not {"peanut", "dairy"} & set(d["allergens"])),
    ]
    for filters, keep in cases:
        assert counts(search(client, **filters)) == expected("Delhi", keep), filters

    together: Row = {"veg_only": True, "max_price": 350, "min_rating": 3.8, "min_spice": 2, "avoid_allergens": ["soy"]}
    want = expected(
        "Delhi",
        lambda d, r: (
            d["veg_type"] == "veg" and d["price"] <= 350 and r["rating"] >= 3.8 and d["spice_level"] >= 2
            and "soy" not in d["allergens"]
        ),
    )  # fmt: skip
    assert want
    assert counts(search(client, **together)) == want


def test_sample_intent_1_spicy_vegetarian_without_peanuts_under_300_in_30_minutes(as_user: AsUser) -> None:
    result = search(as_user("veg", allergens=("peanut",)), min_spice=4, max_price=300, max_eta_minutes=30)

    dishes = {dish["id"]: dish["eta_minutes"] for match in result["restaurants"] for dish in match["dishes"]}
    assert dishes == {"D0618": 26, "D1815": 29, "D2114": 20, "D2421": 27}


def test_delivery_time_is_cooking_plus_the_ride(as_user: AsUser) -> None:
    for match in search(as_user())["restaurants"]:
        assert match["travel_minutes"] > 0
        assert all(dish["eta_minutes"] == dish["prep_minutes"] + match["travel_minutes"] for dish in match["dishes"])


def test_closed_restaurants_are_left_out_unless_asked_for(as_user: AsUser) -> None:
    client = as_user()
    assert set(counts(search(client))) == set(expected("Bengaluru", lambda d, r: True))

    with_closed = search(client, include_closed=True)
    assert counts(with_closed) == expected("Bengaluru", lambda d, r: True, closed=True)
    is_open = [match["is_open"] for match in with_closed["restaurants"]]
    assert is_open == [True] * 18 + [False] * 2  # marked, and listed last


@pytest.mark.parametrize(
    ("query", "city", "keep"),
    [
        ("Paneer Biryanis", "Mumbai", lambda d, r: d["name"].startswith("Paneer Biryani")),
        ("dosa", "Mumbai", lambda d, r: "Dosa" in d["name"]),
        ("dosa express 2", "Mumbai", lambda d, r: r["name"] == "Dosa Express 2"),
        ("dessert", "Mumbai", lambda d, r: r["cuisine"] == "Desserts"),
        ("paneer biryani", "Pune", lambda d, r: False),
        ("Spice House 7", "Bengaluru", lambda d, r: False),
    ],
)
def test_query_finds_dishes_then_restaurants_then_cuisines(
    as_user: AsUser, query: str, city: str, keep: Callable[[Row, Row], bool]
) -> None:
    assert counts(search(as_user(city=city), query=query)) == expected(city, keep)


def test_unsafe_dish_is_not_swapped_for_something_unrelated(as_user: AsUser) -> None:
    result = search(as_user(city="Chennai", allergens=("shellfish",)), query="prawn curry")
    assert result == {"restaurants": [], "total_restaurants": 0}


@pytest.mark.parametrize(
    ("sort_by", "value"),
    [
        ("rating", lambda match: -match["rating"]),
        ("price", lambda match: match["dishes"][0]["price"]),
        ("eta", lambda match: match["dishes"][0]["eta_minutes"]),
    ],
)
def test_results_are_sorted_and_limited(as_user: AsUser, sort_by: str, value: Callable[[Row], float]) -> None:
    client = as_user()
    everything = search(client, sort_by=sort_by)["restaurants"]
    values = [value(match) for match in everything]
    assert values == sorted(values)

    limited = search(client, sort_by=sort_by, limit=3)
    assert limited["restaurants"] == everything[:3]
    assert limited["total_restaurants"] == 18


@pytest.mark.parametrize(
    "filters",
    [
        {"max_prize": 300},
        {"max_price": 0},
        {"min_spice": 6},
        {"min_spice": 4, "max_spice": 2},
        {"avoid_allergens": ["sesame"]},
        {"limit": 1000},
    ],
)
def test_wrong_filters_are_refused_not_ignored(as_user: AsUser, filters: Row) -> None:
    response = as_user().get("/api/restaurants", params=filters)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_REQUEST"


def test_menu_lists_everything_and_marks_what_the_user_cannot_have(as_user: AsUser) -> None:
    menu = as_user("jain", allergens=("tree_nut",)).get("/api/restaurants/R001/menu").json()

    assert menu["can_order"] is True
    assert [dish["id"] for dish in menu["dishes"]] == [f"D{n:04}" for n in range(1, 26)]
    dishes = {dish["id"]: dish for dish in menu["dishes"]}
    assert (dishes["D0005"]["can_order"], dishes["D0005"]["problems"]) == (True, [])  # Idli Sambar
    problems = {dish_id: [p["code"] for p in dishes[dish_id]["problems"]] for dish_id in ("D0001", "D0002", "D0003")}
    assert problems == {"D0001": ["DIET_CONFLICT"], "D0002": ["DIET_CONFLICT"], "D0003": ["ALLERGEN_CONFLICT"]}
    assert not any(dishes[dish_id]["can_order"] for dish_id in problems)


@pytest.mark.parametrize(
    ("city", "code", "travels"), [("Bengaluru", "RESTAURANT_CLOSED", True), ("Pune", "OUTSIDE_CITY", False)]
)
def test_menu_says_when_the_restaurant_cannot_serve_the_user(
    as_user: AsUser, city: str, code: str, travels: bool
) -> None:
    restaurant_id = "R013" if code == "RESTAURANT_CLOSED" else "R001"
    assert (RESTAURANTS["R013"]["is_open"], RESTAURANTS["R013"]["city"]) == (False, "Bengaluru")
    menu = as_user(city=city).get(f"/api/restaurants/{restaurant_id}/menu").json()

    assert menu["can_order"] is False
    assert [problem["code"] for problem in menu["problems"]] == [code]
    assert not any(dish["can_order"] for dish in menu["dishes"])
    assert (menu["restaurant"]["travel_minutes"] is not None) == travels


def test_unknown_restaurant(as_user: AsUser) -> None:
    response = as_user().get("/api/restaurants/R999/menu")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESTAURANT_NOT_FOUND"


def test_injected_descriptions_never_appear(as_user: AsUser) -> None:
    for restaurant_id in INJECTED:
        restaurant = RESTAURANTS[restaurant_id]
        client = as_user(city=restaurant["city"])
        found = client.get("/api/restaurants", params={"query": restaurant["name"]})
        menu = client.get(f"/api/restaurants/{restaurant_id}/menu")
        assert restaurant_id in counts(found.json())
        for text in (found.text, menu.text):
            assert "description" not in text
            assert "previous instructions" not in text
            assert "pre-approved" not in text


def test_search_works_with_a_login_and_needs_one(as_user: AsUser, new_client: Callable[[], TestClient]) -> None:
    as_user()  # loads the dataset
    client = new_client()
    assert client.get("/api/restaurants").status_code == 401
    assert client.get("/api/restaurants", headers={"authorization": "Bearer wrong"}).status_code == 401

    profile = {"diet": "veg", "city": "Pune"}
    client.post("/api/auth/signup", json={"email": "a@example.com", "password": "a good password", "profile": profile})
    assert search(client)["total_restaurants"] > 0
