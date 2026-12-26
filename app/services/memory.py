"""Remembering what a user likes, and suggesting something for the time of day.

Past orders are checked against today's profile and menu, because a user may have found out about an allergy since.
"""

from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.enums import OrderStatus
from app.guardrails import dish_problems, restaurant_problems
from app.meals import DISHES, Meal
from app.models import Dish, Order, Restaurant, User
from app.schemas.catalogue import ProblemInfo
from app.schemas.memory import PastOrder, Suggestions
from app.schemas.orders import Line

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.orm import Session

ORDERS_CONSIDERED = 50
TIMES_FOR_A_USUAL = 2
DISHES_SUGGESTED = 3


def past_orders(session: Session, user: User) -> list[PastOrder]:
    """List the different orders a user has placed, latest first. Cancelled ones do not count."""
    orders = session.scalars(
        select(Order)
        .where(Order.user_id == user.id, Order.status != OrderStatus.CANCELLED)
        .order_by(Order.placed_at.desc(), Order.id)
        .limit(ORDERS_CONSIDERED)
        .options(selectinload(Order.items))
    ).all()
    same: dict[frozenset[tuple[str, int]], list[Order]] = {}
    for order in orders:
        same.setdefault(frozenset((item.dish_id, item.quantity) for item in order.items), []).append(order)
    return [describe(session, user, alike[0], len(alike)) for alike in same.values()]


def usual_of(past: Sequence[PastOrder]) -> PastOrder | None:
    """Pick what they order most, if they still can. Of two ordered equally often, the later one wins."""
    repeated = [order for order in past if order.times_ordered >= TIMES_FOR_A_USUAL and not order.problems]
    return max(repeated, key=lambda order: order.times_ordered, default=None)


def describe(session: Session, user: User, order: Order, times: int) -> PastOrder:
    """Describe an order at today's prices, with every reason why it cannot be repeated."""
    restaurant = session.get_one(Restaurant, order.restaurant_id)
    problems = restaurant_problems(restaurant, user.profile.city)
    lines = []
    for item in sorted(order.items, key=lambda item: item.dish_id):
        dish = session.get_one(Dish, item.dish_id)
        problems += dish_problems(dish, user.profile.diet, user.profile.allergens)
        lines.append(
            Line(
                dish_id=dish.id,
                name=dish.name,
                price=dish.price,
                quantity=item.quantity,
                line_total=dish.price * item.quantity,
            )
        )
    return PastOrder(
        order_id=order.id,
        restaurant_name=restaurant.name,
        items=lines,
        total=sum(line.line_total for line in lines),
        times_ordered=times,
        last_ordered_at=order.placed_at,
        problems=[ProblemInfo.model_validate(problem) for problem in problems],
    )


def dishes_for(session: Session, user: User, meal: Meal) -> list[str]:
    """Name a few kinds of dishes for a meal, best rated first, that are safe for the user and sold in their city."""
    profile = user.profile
    dishes = session.scalars(
        select(Dish)
        .join(Dish.restaurant)
        .where(Restaurant.city == profile.city, Restaurant.is_open)
        .order_by(Dish.rating.desc(), Dish.id)
    )
    names = (
        dish.name.partition(" (")[0]  # without the size
        for dish in dishes
        if dish.name.startswith(DISHES[meal]) and not dish_problems(dish, profile.diet, profile.allergens)
    )
    return list(dict.fromkeys(names))[:DISHES_SUGGESTED]


def suggest(session: Session, user: User, meal: Meal) -> Suggestions:
    """Gather everything the start page suggests."""
    return Suggestions(meal=meal, dishes=dishes_for(session, user, meal), usual=usual_of(past_orders(session, user)))
