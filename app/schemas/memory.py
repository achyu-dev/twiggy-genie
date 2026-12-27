"""What the start page suggests before anyone has said anything."""

import uuid

from pydantic import BaseModel, Field

from app.meals import Meal
from app.schemas.catalogue import ProblemInfo
from app.schemas.common import UtcTime
from app.schemas.orders import Line


class PastOrder(BaseModel):
    """Something the user has ordered before, as it would cost now."""

    order_id: uuid.UUID = Field(description="The latest order with exactly these dishes. Needed to order it again")
    restaurant_name: str
    items: list[Line]
    total: int
    times_ordered: int
    last_ordered_at: UtcTime
    problems: list[ProblemInfo] = Field(description="Why it cannot be ordered now. Empty if it can")


class Suggestions(BaseModel):
    """Ideas that fit the user and the time of day in India."""

    meal: Meal
    dishes: list[str] = Field(description="Kinds of dishes for this meal that the user can order now")
    usual: PastOrder | None = Field(description="What they order most, if they ordered it at least twice and still can")
