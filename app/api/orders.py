"""Endpoints for the cart and orders."""

import uuid

from fastapi import APIRouter, Request

from app.api.deps import Customer, SessionDep
from app.schemas.orders import CartInfo, OrderInfo, PlaceOrder, Preview, SetQuantity
from app.services import carts, orders

router = APIRouter(prefix="/api")


@router.get("/cart", tags=["cart"])
def view_cart(customer: Customer, session: SessionDep) -> CartInfo:
    """Show your cart."""
    return carts.view(session, customer)


@router.put("/cart/items/{dish_id}", tags=["cart"])
def set_quantity(dish_id: str, body: SetQuantity, customer: Customer, session: SessionDep) -> CartInfo:
    """Add a dish, change how many you want, or remove it with a quantity of 0."""
    return carts.set_quantity(session, customer, dish_id, body.quantity, replace_cart=body.replace_cart)


@router.delete("/cart", tags=["cart"])
def empty_cart(customer: Customer, session: SessionDep) -> CartInfo:
    """Take everything out of your cart."""
    return carts.empty(session, customer)


@router.post("/orders/preview", tags=["orders"])
def preview_order(customer: Customer, session: SessionDep) -> Preview:
    """See exactly what would be ordered, and get the confirmation id needed to order it."""
    return orders.preview(session, customer)


@router.post("/orders", status_code=201, tags=["orders"])
def place_order(body: PlaceOrder, request: Request, customer: Customer, session: SessionDep) -> OrderInfo:
    """Place the order you previewed."""
    return orders.place(
        session,
        customer,
        body.confirmation_id,
        acknowledged_total=body.acknowledged_total,
        speed=request.app.state.settings.simulator_speed,
    )


@router.get("/orders", tags=["orders"])
def list_orders(customer: Customer, session: SessionDep) -> list[OrderInfo]:
    """List your latest orders, newest first."""
    return orders.list_orders(session, customer)


@router.get("/orders/{order_id}", tags=["orders"])
def track_order(order_id: uuid.UUID, customer: Customer, session: SessionDep) -> OrderInfo:
    """See where an order is."""
    return orders.get_order(session, customer, order_id)


@router.post("/orders/{order_id}/cancel", tags=["orders"])
def cancel_order(order_id: uuid.UUID, customer: Customer, session: SessionDep) -> OrderInfo:
    """Cancel an order, if the kitchen has not started on it."""
    return orders.cancel(session, customer, order_id)
