"""Restaurant search and menus, always from one user's point of view."""

from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.delivery import travel_minutes
from app.errors import AppError
from app.guardrails import dish_problems, restaurant_problems
from app.models import Dish, Profile, Restaurant
from app.schemas.catalogue import (
    DishInfo,
    Menu,
    MenuItem,
    ProblemInfo,
    RestaurantInfo,
    RestaurantMatch,
    SearchFilters,
    SearchResult,
    SortBy,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from sqlalchemy.orm import Session

DISHES_SHOWN = 5


def search(session: Session, profile: Profile, filters: SearchFilters) -> SearchResult:
    """Find restaurants in the user's city with dishes that they can have and that pass every filter.

    A city has 20 restaurants and 500 dishes, so they are all read and then filtered here. That keeps
    a single definition of the food rules and delivery time, instead of a second copy in SQL.
    """
    statement = select(Restaurant).where(Restaurant.city == profile.city).options(selectinload(Restaurant.dishes))
    restaurants = session.scalars(statement).all()
    dishes = [dish for restaurant in restaurants if fits_place(restaurant, filters) for dish in restaurant.dishes]
    if filters.query is not None:
        dishes = matching_text(dishes, filters.query)

    matches = []
    for restaurant in {dish.restaurant.id: dish.restaurant for dish in dishes}.values():
        travel = travel_minutes(restaurant, profile)
        suitable = [
            describe_dish(dish, travel)
            for dish in dishes
            if dish.restaurant_id == restaurant.id and is_suitable(dish, travel, profile, filters)
        ]
        if suitable:
            suitable.sort(key=dish_order(filters.sort_by))
            matches.append(
                RestaurantMatch(
                    **describe_restaurant(restaurant, travel).model_dump(),
                    dishes=suitable[:DISHES_SHOWN],
                    matching_dishes=len(suitable),
                )
            )

    matches.sort(key=restaurant_order(filters.sort_by))
    return SearchResult(
        restaurants=matches[: filters.limit],
        total_restaurants=len(matches),
        available_cuisines=available_cuisines(restaurants, profile, filters),
    )


def get_menu(session: Session, profile: Profile, restaurant_id: str) -> Menu:
    """Show a full menu, marking what this user cannot have and why.

    Raises:
        AppError: RESTAURANT_NOT_FOUND if there is no such restaurant.
    """
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise AppError("RESTAURANT_NOT_FOUND", f"There is no restaurant with the id {restaurant_id!r}.", 404)

    # A ride from another city would take hours and is never offered, so give no time for it
    travel = travel_minutes(restaurant, profile) if restaurant.city == profile.city else None
    closed_or_too_far = restaurant_problems(restaurant, profile.city)
    items = []
    for dish in sorted(restaurant.dishes, key=lambda dish: dish.id):
        problems = dish_problems(dish, profile.diet, profile.allergens)
        items.append(
            MenuItem(
                **describe_dish(dish, travel).model_dump(),
                can_order=not problems and not closed_or_too_far,
                problems=[ProblemInfo.model_validate(problem) for problem in problems],
            )
        )
    return Menu(
        restaurant=describe_restaurant(restaurant, travel),
        can_order=not closed_or_too_far,
        problems=[ProblemInfo.model_validate(problem) for problem in closed_or_too_far],
        dishes=items,
    )


def matching_text(dishes: list[Dish], query: str) -> list[Dish]:
    """Keep the dishes a search text refers to.

    Dish names are tried first, then restaurant names, then cuisines, and the first that matches wins.
    Otherwise "dosa" would also return the idlis at a restaurant called Dosa Express.
    """
    words = [word.removesuffix("s") for word in query.lower().split()]

    def matches(text: str) -> bool:
        """Check that every word begins a word of the text, so "egg" does not match "veggie"."""
        parts = text.lower().replace("(", " ").replace(")", " ").split()
        return all(any(part.startswith(word) for part in parts) for word in words)

    names: tuple[Callable[[Dish], str], ...] = (
        lambda dish: dish.name,
        lambda dish: dish.restaurant.name,
        lambda dish: dish.restaurant.cuisine,
    )
    for name in names:
        if found := [dish for dish in dishes if matches(name(dish))]:
            return found
    return []


def fits_place(restaurant: Restaurant, filters: SearchFilters) -> bool:
    """Decide whether a restaurant passes the filters that are about restaurants."""
    return (
        (restaurant.is_open or filters.include_closed)
        and (filters.cuisine is None or restaurant.cuisine.lower() == filters.cuisine.lower())
        and (filters.min_rating is None or float(restaurant.rating) >= filters.min_rating)
    )


def available_cuisines(restaurants: Sequence[Restaurant], profile: Profile, filters: SearchFilters) -> list[str]:
    """List the cuisines with something safe for the user, so an assistant need not guess what a city has."""
    avoid = {*profile.allergens, *filters.avoid_allergens}
    return sorted(
        {
            restaurant.cuisine
            for restaurant in restaurants
            if restaurant.is_open and any(not dish_problems(dish, profile.diet, avoid) for dish in restaurant.dishes)
        }
    )


def is_suitable(dish: Dish, travel: int, profile: Profile, filters: SearchFilters) -> bool:
    """Decide whether a dish is safe for the user and passes the filters."""
    if dish_problems(dish, profile.diet, {*profile.allergens, *filters.avoid_allergens}):
        return False
    return (
        (not filters.veg_only or dish.veg_type == "veg")
        and (filters.max_price is None or dish.price <= filters.max_price)
        and (filters.max_eta_minutes is None or dish.prep_minutes + travel <= filters.max_eta_minutes)
        and (filters.min_spice is None or dish.spice_level >= filters.min_spice)
        and (filters.max_spice is None or dish.spice_level <= filters.max_spice)
    )


def dish_order(sort_by: SortBy) -> Callable[[DishInfo], tuple[Any, ...]]:
    """Sort dishes by the chosen value. Ties go to the better rated, then to the id, so results never shuffle."""
    match sort_by:
        case SortBy.RATING:
            return lambda dish: (-dish.rating, dish.price, dish.id)
        case SortBy.PRICE:
            return lambda dish: (dish.price, -dish.rating, dish.id)
        case SortBy.ETA:
            return lambda dish: (dish.eta_minutes, -dish.rating, dish.id)


def restaurant_order(sort_by: SortBy) -> Callable[[RestaurantMatch], tuple[Any, ...]]:
    """Sort restaurants by their own rating, or by their cheapest or fastest matching dish."""
    match sort_by:
        case SortBy.RATING:
            return lambda match: (not match.is_open, -match.rating, match.id)
        case SortBy.PRICE:
            return lambda match: (not match.is_open, match.dishes[0].price, -match.rating, match.id)
        case SortBy.ETA:
            return lambda match: (not match.is_open, match.dishes[0].eta_minutes, -match.rating, match.id)


def describe_restaurant(restaurant: Restaurant, travel: int | None) -> RestaurantInfo:
    """Pick the fields to show. The description is not one of them."""
    return RestaurantInfo(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=float(restaurant.rating),
        price_band=restaurant.price_band,
        is_open=restaurant.is_open,
        open_hours=restaurant.open_hours,
        travel_minutes=travel,
    )


def describe_dish(dish: Dish, travel: int | None) -> DishInfo:
    """Pick the fields to show, with the delivery time for this user."""
    return DishInfo(
        id=dish.id,
        name=dish.name,
        price=dish.price,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens,
        rating=float(dish.rating),
        prep_minutes=dish.prep_minutes,
        eta_minutes=None if travel is None else dish.prep_minutes + travel,
    )
