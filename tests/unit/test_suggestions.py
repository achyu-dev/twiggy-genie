"""Offers can only hold dishes that the tools returned and the user can order."""

import json
from typing import Any

import pytest

from app.suggestions import offer_dishes


def dish(dish_id: str, **changes: object) -> dict[str, Any]:
    return {"id": dish_id, "name": f"Dish {dish_id}", "price": 200, "rating": 4.5, "eta_minutes": 30} | changes


def result(content: dict[str, Any]) -> dict[str, Any]:
    return {"role": "tool", "tool_call_id": "c", "content": json.dumps(content)}


def search(*dishes: dict[str, Any], is_open: bool = True) -> dict[str, Any]:
    return result({"restaurants": [{"name": "Chaat Hub 1", "is_open": is_open, "dishes": dishes}]})


def menu(*dishes: dict[str, Any], can_order: bool = True) -> dict[str, Any]:
    return result({"restaurant": {"name": "Chaat Hub 1"}, "can_order": can_order, "dishes": dishes})


def offer(*dish_ids: str, **changes: object) -> dict[str, Any]:
    return {"dishes": [{"dish_id": each, "taste": "Mild"} for each in dish_ids], "question": "Which one?"} | changes


def test_facts_come_from_the_latest_results() -> None:
    history = [
        {"role": "user", "content": "lunch"},
        search(dish("D1"), dish("D2")),
        result({"items": []}),
        menu(dish("D1", price=250, can_order=True)),
    ]
    answer = offer_dishes(history, offer("D2", "D1"))
    assert answer["question"] == "Which one?"
    assert [(each["dish_id"], each["price"]) for each in answer["suggestions"]] == [("D2", 200), ("D1", 250)]
    assert answer["suggestions"][0] == {
        "dish_id": "D2",
        "name": "Dish D2",
        "restaurant_name": "Chaat Hub 1",
        "price": 200,
        "rating": 4.5,
        "eta_minutes": 30,
        "taste": "Mild",
    }


@pytest.mark.parametrize(
    "later",
    [
        search(dish("D2"), is_open=False),
        search(dish("D2", eta_minutes=None)),
        menu(dish("D2", can_order=False)),
        menu(dish("D2", can_order=True), can_order=False),
    ],
)
def test_dishes_the_user_cannot_order_are_refused(later: dict[str, Any]) -> None:
    history = [search(dish("D1"), dish("D2")), later]
    assert offer_dishes(history, offer("D1", "D2"))["error"].startswith("UNKNOWN_DISH: D2 did not")


@pytest.mark.parametrize(
    "arguments",
    [offer("D1"), offer("D1", "D1"), offer("D1", "D2", "D3", "D4"), offer("D1", "D2", question=" "), {}],
)
def test_malformed_offers_are_refused(arguments: dict[str, Any]) -> None:
    history = [search(*(dish(f"D{number}") for number in range(1, 5)))]
    assert offer_dishes(history, arguments)["error"].startswith("INVALID_OFFER")
