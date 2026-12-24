import pytest

from app.enums import Allergen, City, Diet, VegType
from app.guardrails import Problem, dish_problems, restaurant_problems, spending_warnings
from app.models import Dish, Restaurant


def dish(veg_type: VegType = VegType.VEG, *, jain: bool = False, allergens: tuple[str, ...] = ()) -> Dish:
    return Dish(name="Test dish", veg_type=veg_type, jain_friendly=jain, allergens=list(allergens))


def codes(problems: list[Problem]) -> list[str]:
    return [problem.code for problem in problems]


@pytest.mark.parametrize(
    ("diet", "plain_veg", "jain_veg", "egg", "nonveg"),
    [
        (Diet.VEG, True, True, False, False),
        (Diet.JAIN, False, True, False, False),
        (Diet.EGGETARIAN, True, True, True, False),
        (Diet.NONVEG, True, True, True, True),
    ],
)
def test_each_diet_allows_the_right_dishes(
    diet: Diet, plain_veg: bool, jain_veg: bool, egg: bool, nonveg: bool
) -> None:
    dishes = [dish(), dish(jain=True), dish(VegType.EGG), dish(VegType.NONVEG)]
    assert [not dish_problems(d, diet, []) for d in dishes] == [plain_veg, jain_veg, egg, nonveg]


def test_a_jain_label_on_a_meat_dish_does_not_make_it_jain() -> None:
    assert codes(dish_problems(dish(VegType.NONVEG, jain=True), Diet.JAIN, [])) == ["DIET_CONFLICT"]


@pytest.mark.parametrize("allergen", list(Allergen))
def test_each_allergen_is_caught(allergen: Allergen) -> None:
    others = [other for other in Allergen if other != allergen]
    risky = dish(allergens=(allergen.value,))

    assert codes(dish_problems(risky, Diet.NONVEG, [allergen])) == ["ALLERGEN_CONFLICT"]
    assert codes(dish_problems(risky, Diet.NONVEG, [allergen.value])) == ["ALLERGEN_CONFLICT"]
    assert dish_problems(risky, Diet.NONVEG, others) == []


def test_every_problem_is_reported() -> None:
    risky = dish(VegType.EGG, allergens=("egg", "dairy", "soy"))
    problems = dish_problems(risky, Diet.VEG, [Allergen.DAIRY, Allergen.EGG])

    assert codes(problems) == ["DIET_CONFLICT", "ALLERGEN_CONFLICT"]
    assert problems[1].message == "Test dish contains dairy, egg."


def test_closed_and_distant_restaurants_are_caught() -> None:
    restaurant = Restaurant(name="Test Kitchen", city=City.PUNE, is_open=True)
    assert restaurant_problems(restaurant, City.PUNE) == []
    assert codes(restaurant_problems(restaurant, City.DELHI)) == ["OUTSIDE_CITY"]

    restaurant.is_open = False
    assert codes(restaurant_problems(restaurant, City.PUNE)) == ["RESTAURANT_CLOSED"]


@pytest.mark.parametrize(
    ("total", "budget", "expected"),
    [
        (2000, None, []),
        (2001, None, ["HIGH_TOTAL"]),
        (500, 500, []),
        (501, 500, ["OVER_BUDGET"]),
        (2001, 5000, ["HIGH_TOTAL"]),
        (2001, 500, ["HIGH_TOTAL", "OVER_BUDGET"]),
    ],
)
def test_spending_warnings_start_just_above_the_limit(total: int, budget: int | None, expected: list[str]) -> None:
    assert codes(spending_warnings(total, budget)) == expected
