"""Turning a cart into an order, and moving orders through their lifecycle.

An order can only be placed with a confirmation id, which only a preview creates. That rule lives here
and not in an assistant's instructions, so no prompt, mistaken or malicious, can talk its way past it.
"""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import exists, select

from app.enums import OrderStatus
from app.errors import AppError
from app.guardrails import Problem, spending_warnings
from app.models import Confirmation, Order, OrderEvent, OrderItem, Restaurant, User
from app.schemas.catalogue import ProblemInfo
from app.schemas.orders import Line, OrderInfo, OrderStep, Preview
from app.services.carts import (
    cart_eta,
    cart_lines,
    cart_problems,
    empty,
    lock_cart,
    refuse_if_any,
    save_change,
    set_quantity,
    void_confirmations,
)

if TYPE_CHECKING:
    import uuid
    from collections.abc import Sequence

    from sqlalchemy.orm import Session

    from app.models import Cart
    from app.schemas.orders import CartInfo

CONFIRMATION_LIFETIME = timedelta(minutes=10)
ORDERS_LISTED = 20
# Key in session.info for the ids of users whose orders changed, which the order feed picks up
CHANGED_FOR = "orders_changed_for"

# What follows each status, and how far into the delivery time it happens
NEXT_STATUS = {
    OrderStatus.PLACED: (OrderStatus.ACCEPTED, 0.10),
    OrderStatus.ACCEPTED: (OrderStatus.PREPARING, 0.25),
    OrderStatus.PREPARING: (OrderStatus.OUT_FOR_DELIVERY, 0.60),
    OrderStatus.OUT_FOR_DELIVERY: (OrderStatus.DELIVERED, 1.00),
}
CANCELLABLE = {OrderStatus.PLACED, OrderStatus.ACCEPTED}


def preview(session: Session, user: User) -> Preview:
    """Check the cart and describe exactly what would be ordered, with an id that confirms it.

    Raises:
        AppError: CART_EMPTY, or a food rule's code if something in the cart cannot be ordered.
    """
    cart = lock_cart(session, user)
    restaurant = check_cart(session, user, cart)
    lines = cart_lines(cart)
    total = sum(line.line_total for line in lines)

    void_confirmations(session, user)
    confirmation = Confirmation(
        user_id=user.id,
        cart_hash=hash_lines(lines),
        total=total,
        expires_at=datetime.now(UTC) + CONFIRMATION_LIFETIME,
    )
    session.add(confirmation)
    session.flush()
    return Preview(
        confirmation_id=confirmation.id,
        expires_at=confirmation.expires_at,
        restaurant_name=restaurant.name,
        items=lines,
        total=total,
        address=delivery_address(user),
        eta_minutes=cart_eta(user, cart, restaurant),
        warnings=[ProblemInfo.model_validate(warning) for warning in spending_warnings(total, user.profile.budget)],
    )


def place(
    session: Session, user: User, confirmation_id: uuid.UUID, *, acknowledged_total: int | None, speed: float
) -> OrderInfo:
    """Place the order that a preview described.

    Args:
        session: Database session.
        user: Who is ordering.
        confirmation_id: From the preview.
        acknowledged_total: The total the user agreed to a second time, needed when the preview had warnings.
        speed: How many times faster than real life the order moves on.

    Raises:
        AppError: CONFIRMATION_INVALID, CONFIRMATION_USED or CONFIRMATION_EXPIRED; PRICE_CHANGED;
            SPENDING_NOT_ACKNOWLEDGED; or a food rule's code if the cart can no longer be ordered.
    """
    # The lock makes simultaneous attempts take turns, so the second one finds the id already used
    cart = lock_cart(session, user)
    confirmation = usable_confirmation(session, user, confirmation_id)

    restaurant = check_cart(session, user, cart)
    lines = cart_lines(cart)
    if hash_lines(lines) != confirmation.cart_hash:
        raise AppError("PRICE_CHANGED", "The cart or its prices changed after the preview. Preview it again.", 409)
    check_spending(spending_warnings(confirmation.total, user.profile.budget), confirmation.total, acknowledged_total)

    now = datetime.now(UTC)
    confirmation.used_at = now
    order = Order(
        user_id=user.id,
        restaurant_id=restaurant.id,
        confirmation_id=confirmation.id,
        status=OrderStatus.PLACED,
        total=confirmation.total,
        address=delivery_address(user),
        eta_minutes=cart_eta(user, cart, restaurant),
        placed_at=now,
        items=[OrderItem(**line.model_dump(exclude={"line_total"})) for line in lines],
        events=[OrderEvent(status=OrderStatus.PLACED, created_at=now)],
    )
    order.next_status_at = due_at(order, speed)
    session.add(order)
    cart.items.clear()
    save_change(session, user, cart)
    session.info["order_placed"] = True  # wakes the simulator once this is saved
    note_change(session, order)
    return describe_order(session, order)


def usable_confirmation(session: Session, user: User, confirmation_id: uuid.UUID) -> Confirmation:
    """Find one of the user's own confirmations, and check that it can still be used."""
    confirmation = session.scalar(
        select(Confirmation).where(Confirmation.id == confirmation_id, Confirmation.user_id == user.id)
    )
    if confirmation is None:
        # Also the answer for another user's id, so that guessing reveals nothing
        raise AppError(
            "CONFIRMATION_INVALID", "This confirmation id is not valid for the current cart. Preview it again.", 409
        )
    if confirmation.used_at is not None:
        raise AppError("CONFIRMATION_USED", "This confirmation id was already used to place an order.", 409)
    if confirmation.expires_at <= datetime.now(UTC):
        raise AppError("CONFIRMATION_EXPIRED", "This confirmation id has expired. Preview the cart again.", 409)
    return confirmation


def check_cart(session: Session, user: User, cart: Cart) -> Restaurant:
    """Refuse an empty or unsuitable cart, and return the restaurant it is for."""
    restaurant = session.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    if restaurant is None:
        raise AppError("CART_EMPTY", "The cart is empty.", 409)
    refuse_if_any(cart_problems(user, cart, restaurant))
    return restaurant


def check_spending(warnings: list[Problem], total: int, acknowledged_total: int | None) -> None:
    """Refuse a high total unless the user agreed to that exact amount a second time."""
    if warnings and acknowledged_total != total:
        reasons = " ".join(warning.message for warning in warnings)
        raise AppError(
            "SPENDING_NOT_ACKNOWLEDGED",
            f"{reasons} Ask the user again, and only if they agree, repeat with acknowledged_total set to {total}.",
            409,
        )


def hash_lines(lines: list[Line]) -> str:
    """Fingerprint the dishes, quantities and prices, so that any difference shows."""
    content = json.dumps([[line.dish_id, line.quantity, line.price] for line in lines])
    return hashlib.sha256(content.encode()).hexdigest()


def delivery_address(user: User) -> str:
    """Where the order goes. It only ever comes from the user's own profile."""
    return user.profile.address or f"{user.profile.city.value} city centre"


def list_orders(session: Session, user: User) -> list[OrderInfo]:
    """List the user's latest orders, newest first."""
    orders = session.scalars(
        select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc(), Order.id).limit(ORDERS_LISTED)
    )
    return [describe_order(session, order) for order in orders]


def get_order(session: Session, user: User, order_id: uuid.UUID) -> OrderInfo:
    """Show one of the user's own orders.

    Raises:
        AppError: ORDER_NOT_FOUND, also when the order belongs to someone else.
    """
    return describe_order(session, own_order(session, user, order_id))


def latest_order(session: Session, user: User) -> OrderInfo:
    """Show the user's most recent order.

    Raises:
        AppError: ORDER_NOT_FOUND if they have never ordered.
    """
    order = session.scalar(
        select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc(), Order.id).limit(1)
    )
    if order is None:
        raise AppError("ORDER_NOT_FOUND", "You have not placed any orders.", 404)
    return describe_order(session, order)


def cancel(session: Session, user: User, order_id: uuid.UUID) -> OrderInfo:
    """Cancel an order that the kitchen has not started.

    Raises:
        AppError: ORDER_NOT_FOUND, or CANNOT_CANCEL if it is too late.
    """
    order = own_order(session, user, order_id, lock=True)
    if order.status not in CANCELLABLE:
        raise AppError(
            "CANNOT_CANCEL", f"The order is {order.status.value}. It can only be cancelled before PREPARING.", 409
        )
    order.status = OrderStatus.CANCELLED
    order.next_status_at = None
    order.events.append(OrderEvent(status=OrderStatus.CANCELLED, created_at=datetime.now(UTC)))
    note_change(session, order)
    session.flush()
    return describe_order(session, order)


def reorder(session: Session, user: User, order_id: uuid.UUID) -> CartInfo:
    """Replace the cart with the dishes of an earlier order, at today's prices. It still needs a preview and a yes.

    Raises:
        AppError: ORDER_NOT_FOUND, or a food rule's code if any dish cannot be ordered now. The cart stays as it was.
    """
    order = own_order(session, user, order_id)
    empty(session, user)
    for item in order.items:
        cart = set_quantity(session, user, item.dish_id, item.quantity)
    return cart


def note_change(session: Session, order: Order) -> None:
    """Remember whose order changed, so that their open pages hear about it once it is saved."""
    session.info.setdefault(CHANGED_FOR, set()).add(order.user_id)


def own_order(session: Session, user: User, order_id: uuid.UUID, *, lock: bool = False) -> Order:
    """Find an order only if it belongs to the user."""
    statement = select(Order).where(Order.id == order_id, Order.user_id == user.id)
    order = session.scalar(statement.with_for_update() if lock else statement)
    if order is None:
        raise AppError("ORDER_NOT_FOUND", "You have no such order.", 404)
    return order


def due_at(order: Order, speed: float) -> datetime | None:
    """When the order's next status is due, or None if it is finished."""
    if order.status not in NEXT_STATUS:
        return None
    _, share = NEXT_STATUS[order.status]
    return order.placed_at + timedelta(minutes=order.eta_minutes * share / speed)


def advance_due_orders(session: Session, speed: float) -> bool:
    """Move on every order whose next status is due, by as many steps as the time allows.

    Returns:
        Whether any order is still on its way.
    """
    now = datetime.now(UTC)
    # Skips orders being cancelled at this moment; they are looked at again in the next round
    due: Sequence[Order] = session.scalars(
        select(Order).where(Order.next_status_at <= now).with_for_update(skip_locked=True)
    ).all()
    for order in due:
        note_change(session, order)
        while order.next_status_at and order.next_status_at <= now:
            order.status, _ = NEXT_STATUS[order.status]
            order.events.append(OrderEvent(status=order.status, created_at=order.next_status_at))
            order.next_status_at = due_at(order, speed)
    session.flush()
    return bool(session.scalar(select(exists().where(Order.next_status_at.is_not(None)))))


def describe_order(session: Session, order: Order) -> OrderInfo:
    """Describe an order from the copies it keeps, not from today's menu."""
    return OrderInfo(
        id=order.id,
        status=order.status,
        restaurant_id=order.restaurant_id,
        restaurant_name=session.get_one(Restaurant, order.restaurant_id).name,
        items=[
            Line(
                dish_id=item.dish_id,
                name=item.name,
                price=item.price,
                quantity=item.quantity,
                line_total=item.price * item.quantity,
            )
            for item in sorted(order.items, key=lambda item: item.dish_id)
        ],
        total=order.total,
        address=order.address,
        eta_minutes=order.eta_minutes,
        placed_at=order.placed_at,
        can_cancel=order.status in CANCELLABLE,
        history=[OrderStep.model_validate(event) for event in order.events],
    )
