"""Meals follow the clock in India."""

from datetime import UTC, datetime

import pytest

from app.meals import DISHES, INDIA, Meal, meal_at


@pytest.mark.parametrize(
    ("hour", "meal"),
    [
        (4, Meal.LATE),
        (5, Meal.BREAKFAST),
        (10, Meal.BREAKFAST),
        (11, Meal.LUNCH),
        (16, Meal.SNACK),
        (19, Meal.DINNER),
        (23, Meal.LATE),
        (0, Meal.LATE),
    ],
)
def test_each_hour_has_a_meal(hour: int, meal: Meal) -> None:
    assert meal_at(datetime(2026, 12, 26, hour, 59, tzinfo=INDIA)) == meal
    assert DISHES[meal]


def test_the_server_can_be_anywhere() -> None:
    # Two in the morning in London is half past seven in India
    assert meal_at(datetime(2026, 12, 26, 2, 0, tzinfo=UTC)) == Meal.BREAKFAST
