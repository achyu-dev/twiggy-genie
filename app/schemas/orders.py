"""What carts and orders accept and return."""

import uuid
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.enums import OrderStatus
from app.schemas.catalogue import ProblemInfo
from app.schemas.common import UtcTime

type Quantity = Annotated[
    int, Field(ge=0, le=50, description="How many the cart should hold in total, not how many more. 0 removes the dish")
]


class SetQuantity(BaseModel):
    """How many of a dish to have in the cart."""

    model_config = ConfigDict(json_schema_extra={"example": {"quantity": 2}})

    quantity: Quantity
    replace_cart: bool = Field(
        False, description="Empty the cart first if it holds dishes from another restaurant, instead of refusing"
    )


class Line(BaseModel):
    """One dish in a cart or order."""

    model_config = ConfigDict(from_attributes=True)

    dish_id: str
    name: str
    price: int = Field(description="Of one, in rupees")
    quantity: int
    line_total: int


class CartInfo(BaseModel):
    """What is in the cart now."""

    restaurant_id: str | None
    restaurant_name: str | None
    items: list[Line]
    total: int = Field(description="In rupees. There are no other fees")
    eta_minutes: int | None = Field(description="Time until delivery if ordered now")
    can_order: bool
    problems: list[ProblemInfo] = Field(description="What must be fixed before ordering")


class Preview(BaseModel):
    """Exactly what would be ordered. Show it to the user and wait for them to agree before placing the order."""

    confirmation_id: uuid.UUID = Field(description="Needed to place the order. Works once, for this exact cart")
    expires_at: UtcTime
    restaurant_name: str
    items: list[Line]
    total: int
    address: str
    eta_minutes: int
    warnings: list[ProblemInfo] = Field(
        description="If there are any, tell the user, and get a second, separate yes to this total"
    )


class PlaceOrder(BaseModel):
    """The user's agreement to a preview."""

    confirmation_id: uuid.UUID
    acknowledged_total: int | None = Field(
        None,
        description="Only when the preview had warnings: the total in rupees that the user agreed to a second time",
    )


class OrderStep(BaseModel):
    """A status and when it was reached."""

    model_config = ConfigDict(from_attributes=True)

    status: OrderStatus
    created_at: UtcTime


class OrderInfo(BaseModel):
    """A placed order."""

    id: uuid.UUID
    status: OrderStatus
    restaurant_id: str
    restaurant_name: str
    items: list[Line]
    total: int
    address: str
    eta_minutes: int = Field(description="Delivery time promised when the order was placed")
    placed_at: UtcTime
    can_cancel: bool
    history: list[OrderStep]
