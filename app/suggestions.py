"""Letting Genie offer a few dishes to choose from.

Only Genie has this tool, because only the web app can show the result as buttons. Genie picks the dishes and says
how they taste. The names, prices, ratings and times come from what the search returned, so Genie cannot make them up.
"""

import json
import re
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from app.llm import Message

TOOL_NAME = "offer_dishes"
OVER_LIMIT = "OVER_LIMIT"

# Not a `type` alias: its description would sit beside a $ref in the schema, where Gemini ignores it
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class Choice(BaseModel):
    """A dish that Genie suggests."""

    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(description='From search_restaurants or get_menu, such as "D0005"')
    taste: ShortText = Field(
        description="What it is like to eat and how that suits the request, in 4 to 10 words. Such as "
        '"Steamed and mild, so easy on the stomach" or "Crisp outside, with a fiery chutney". No numbers'
    )


class Offer(BaseModel):
    """What Genie passes to the tool."""

    model_config = ConfigDict(extra="forbid")

    dishes: list[Choice] = Field(min_length=2, max_length=3, description="Different kinds of dishes, best first")
    question: ShortText = Field(
        description="One short sentence that asks which one they want. If what they asked for is not available, or not "
        "safe for them, say that and why first. If a dish costs more than their limit, say that and name the limit"
    )


class Suggestion(BaseModel):
    """A dish the user can choose."""

    dish_id: str
    name: str
    restaurant_name: str
    price: int
    rating: float
    eta_minutes: int
    taste: str


def describe_tool() -> Message:
    """Describe the tool to the language model."""
    return {
        "type": "function",
        "function": {
            "name": TOOL_NAME,
            "description": "Show the user two or three dishes as buttons, and end your turn. Nothing goes in the cart.",
            "parameters": Offer.model_json_schema(),
        },
    }


def offer_dishes(
    history: Sequence[Message], arguments: dict[str, Any], price_limit: int | None = None
) -> dict[str, Any]:
    """Check an offer, and fill in the facts about each dish.

    Args:
        history: The conversation, with the results of earlier tool calls.
        arguments: What the model passed, in the shape of Offer.
        price_limit: The highest price that was searched for. Dishes above it are offered only if the user is told.

    Returns:
        The suggestions and the question, or the reason why they cannot be shown.
    """
    try:
        offer = Offer(**arguments)
    except ValidationError as error:
        problems = "; ".join(f"{'.'.join(map(str, each['loc']))}: {each['msg']}" for each in error.errors())
        return {"error": f"INVALID_OFFER: {problems}"}
    if len({choice.dish_id for choice in offer.dishes}) < len(offer.dishes):
        return {"error": "INVALID_OFFER: Each dish can be offered once."}

    found = find_dishes(history)
    unknown = [choice.dish_id for choice in offer.dishes if choice.dish_id not in found]
    if unknown:
        return {
            "error": f"UNKNOWN_DISH: {', '.join(unknown)} did not come from a search, or this user cannot order it. "
            "Offer only dishes that the tools returned."
        }
    suggestions = [Suggestion(**found[choice.dish_id], taste=choice.taste) for choice in offer.dishes]
    question = offer.question
    if price_limit is not None and not names_amount(question, price_limit):
        above = [each for each in suggestions if each.price > price_limit]
        if above and not was_told_about_limit(history):
            dish = above[0]
            return {
                "error": f"{OVER_LIMIT}: You searched up to ₹{price_limit}, but {dish.name} costs ₹{dish.price}. "
                f"Offer dishes within ₹{price_limit}. If there are none, say so in the question and name the limit."
            }
        if above:  # it ignored that, so say it here rather than refuse again and again
            who = "These" if len(above) == len(suggestions) else "Some of these"
            question = f"{who} cost more than ₹{price_limit}. {question}"
    return {"suggestions": [each.model_dump() for each in suggestions], "question": question}


def names_amount(text: str, amount: int) -> bool:
    """Check whether a text mentions an amount, written like 1500 or 1,500."""
    return str(amount) in re.findall(r"\d+", text.replace(",", ""))


def was_told_about_limit(history: Sequence[Message]) -> bool:
    """Check whether an offer was already refused for its price since the user's latest message."""
    for message in reversed(history):
        if message["role"] == "user":
            return False
        if message["role"] == "tool" and json.loads(message["content"]).get("error", "").startswith(OVER_LIMIT):
            return True
    return False


def find_dishes(history: Sequence[Message]) -> dict[str, dict[str, Any]]:
    """Collect the dishes this user can order from earlier searches and menus. The latest facts win."""
    found: dict[str, dict[str, Any]] = {}
    for message in history:
        if message["role"] != "tool":
            continue
        result = json.loads(message["content"])
        if "restaurants" in result:
            places = [(place, place["is_open"], place["dishes"]) for place in result["restaurants"]]
        elif "restaurant" in result:
            places = [(result["restaurant"], result["can_order"], result["dishes"])]
        else:
            continue
        for place, takes_orders, dishes in places:
            for dish in dishes:
                if takes_orders and dish.get("can_order", True) and dish["eta_minutes"] is not None:
                    found[dish["id"]] = {
                        "dish_id": dish["id"],
                        "name": dish["name"],
                        "restaurant_name": place["name"],
                        "price": dish["price"],
                        "rating": dish["rating"],
                        "eta_minutes": dish["eta_minutes"],
                    }
                else:
                    found.pop(dish["id"], None)
    return found
