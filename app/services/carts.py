"""The cart. Every change is checked against the user's food rules before it is saved."""

from typing import TYPE_CHECKING

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.delivery import travel_minutes
from app.errors import AppError
from app.guardrails import Problem, dish_problems, restaurant_problems
from app.models import Cart, CartItem, Confirmation, Dish, Restaurant, User
from app.schemas.catalogue import ProblemInfo
from app.schemas.orders import CartInfo, Line

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


def lock_cart(session: Session, user: User) -> Cart:
    """Get the user's cart, creating it if needed, and make their other requests wait until this one ends.

    Without the lock, a cart could change between being checked and being ordered.
    """
    session.execute(insert(Cart).values(user_id=user.id).on_conflict_do_nothing(index_elements=["user_id"]))
    return session.scalars(select(Cart).where(Cart.user_id == user.id).with_for_update()).one()


def set_quantity(session: Session, user: User, dish_id: str, quantity: int, *, replace_cart: bool = False) -> CartInfo:
    """Set how many of a dish the cart holds. Zero removes it.

    Raises:
        AppError: DISH_NOT_FOUND; DIET_CONFLICT, ALLERGEN_CONFLICT, RESTAURANT_CLOSED or OUTSIDE_CITY if the
            user cannot have it; OTHER_RESTAURANT_IN_CART if the cart is in use for another restaurant.
    """
    dish = session.get(Dish, dish_id)
    if dish is None:
        raise AppError("DISH_NOT_FOUND", f"There is no dish with the id {dish_id!r}.", 404)
    # Removing is always allowed, so that a dish that has become unsuitable can be taken out
    if quantity > 0:
        refuse_if_any(
            restaurant_problems(dish.restaurant, user.profile.city)
            + dish_problems(dish, user.profile.diet, user.profile.allergens)
        )

    cart = lock_cart(session, user)
    if quantity > 0 and cart.items and cart.restaurant_id != dish.restaurant_id:
        if not replace_cart:
            raise AppError(
                "OTHER_RESTAURANT_IN_CART",
                "The cart has dishes from another restaurant, and an order can only come from one. "
                "Remove them first, or replace the cart.",
                409,
            )
        cart.items.clear()

    item = next((item for item in cart.items if item.dish_id == dish_id), None)
    if quantity == 0:
        if item:
            cart.items.remove(item)
    elif item:
        item.quantity = quantity
    else:
        cart.items.append(CartItem(dish=dish, quantity=quantity))
    cart.restaurant_id = dish.restaurant_id if quantity > 0 else cart.restaurant_id
    save_change(session, user, cart)
    return describe_cart(session, user, cart)


def empty(session: Session, user: User) -> CartInfo:
    """Take everything out of the cart."""
    cart = lock_cart(session, user)
    cart.items.clear()
    save_change(session, user, cart)
    return describe_cart(session, user, cart)


def view(session: Session, user: User) -> CartInfo:
    """Show the cart."""
    return describe_cart(session, user, session.scalar(select(Cart).where(Cart.user_id == user.id)))


def save_change(session: Session, user: User, cart: Cart) -> None:
    """Save the cart and cancel any preview of how it was before."""
    if not cart.items:
        cart.restaurant_id = None
    session.flush()
    void_confirmations(session, user)


def void_confirmations(session: Session, user: User) -> None:
    """Make the user's unused confirmation ids stop working, because what they were shown is out of date."""
    session.execute(delete(Confirmation).where(Confirmation.user_id == user.id, Confirmation.used_at.is_(None)))


def cart_problems(user: User, cart: Cart, restaurant: Restaurant) -> list[Problem]:
    """Check the whole cart again. The profile or the restaurant may have changed since dishes were added."""
    problems = restaurant_problems(restaurant, user.profile.city)
    for item in sorted_items(cart):
        problems += dish_problems(item.dish, user.profile.diet, user.profile.allergens)
    return problems


def refuse_if_any(problems: list[Problem]) -> None:
    """Stop with an error that lists every problem, under the code of the first."""
    if problems:
        raise AppError(problems[0].code, " ".join(problem.message for problem in problems), 409)


def sorted_items(cart: Cart) -> list[CartItem]:
    """List the items in a fixed order."""
    return sorted(cart.items, key=lambda item: item.dish_id)


def cart_lines(cart: Cart) -> list[Line]:
    """Describe the items at their current prices."""
    return [
        Line(
            dish_id=item.dish_id,
            name=item.dish.name,
            price=item.dish.price,
            quantity=item.quantity,
            line_total=item.dish.price * item.quantity,
        )
        for item in sorted_items(cart)
    ]


def cart_eta(user: User, cart: Cart, restaurant: Restaurant) -> int:
    """Time until delivery. Dishes are cooked side by side, so the slowest one decides."""
    return max(item.dish.prep_minutes for item in cart.items) + travel_minutes(restaurant, user.profile)


def describe_cart(session: Session, user: User, cart: Cart | None) -> CartInfo:
    """Describe a cart, or an empty one if the user has none yet."""
    restaurant = session.get(Restaurant, cart.restaurant_id) if cart and cart.restaurant_id else None
    if cart is None or restaurant is None:
        return CartInfo(
            restaurant_id=None,
            restaurant_name=None,
            items=[],
            total=0,
            eta_minutes=None,
            can_order=False,
            problems=[ProblemInfo(code="CART_EMPTY", message="The cart is empty.")],
        )
    lines = cart_lines(cart)
    problems = cart_problems(user, cart, restaurant)
    return CartInfo(
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=lines,
        total=sum(line.line_total for line in lines),
        eta_minutes=cart_eta(user, cart, restaurant) if restaurant.city == user.profile.city else None,
        can_order=not problems,
        problems=[ProblemInfo.model_validate(problem) for problem in problems],
    )
