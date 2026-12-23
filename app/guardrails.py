"""The food rules that nothing may skip: what a user can eat, and which restaurants can serve them.

Labels in the dataset decide. Names and descriptions are never consulted, because restaurants write
those themselves and some contain instructions meant to trick an assistant.
"""

from typing import TYPE_CHECKING, NamedTuple

from app.enums import Allergen, City, Diet, VegType

if TYPE_CHECKING:
    from collections.abc import Collection

    from app.models import Dish, Restaurant


class Problem(NamedTuple):
    """One reason something cannot be ordered."""

    code: str
    message: str


def fits_diet(dish: Dish, diet: Diet) -> bool:
    """Decide whether a diet allows a dish."""
    match diet:
        case Diet.VEG:
            return dish.veg_type == VegType.VEG
        case Diet.JAIN:
            return dish.veg_type == VegType.VEG and dish.jain_friendly
        case Diet.EGGETARIAN:
            return dish.veg_type in {VegType.VEG, VegType.EGG}
        case Diet.NONVEG:
            return True


def dish_problems(dish: Dish, diet: Diet, avoid: Collection[Allergen | str]) -> list[Problem]:
    """List why a user cannot have a dish. An empty list means it is safe for them."""
    problems = []
    if not fits_diet(dish, diet):
        kind = "not Jain-friendly" if dish.veg_type == VegType.VEG else dish.veg_type.value
        problems.append(Problem("DIET_CONFLICT", f"{dish.name} is {kind}, which does not fit a {diet.value} diet."))
    if found := sorted(set(dish.allergens) & set(avoid)):
        problems.append(Problem("ALLERGEN_CONFLICT", f"{dish.name} contains {', '.join(found)}."))
    return problems


def restaurant_problems(restaurant: Restaurant, city: City) -> list[Problem]:
    """List why a restaurant cannot serve a user in this city."""
    problems = []
    if not restaurant.is_open:
        problems.append(Problem("RESTAURANT_CLOSED", f"{restaurant.name} is closed and cannot take orders."))
    if restaurant.city != city:
        problems.append(Problem("OUTSIDE_CITY", f"{restaurant.name} delivers only in {restaurant.city.value}."))
    return problems
