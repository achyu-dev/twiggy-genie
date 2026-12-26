"""Letting Genie offer a few dishes to choose from.

Only Genie has this tool, because only the web app can show the result as buttons. Genie picks the dishes and says
how they taste. The names, prices, ratings and times come from what the search returned, so Genie cannot make them up.
"""

import json
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from app.llm import Message

TOOL_NAME = "offer_dishes"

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
        "safe for them, say that and why first"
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


def offer_dishes(history: Sequence[Message], arguments: dict[str, Any]) -> dict[str, Any]:
    """Check an offer, and fill in the facts about each dish.

    Args:
        history: The conversation, with the results of earlier tool calls.
        arguments: What the model passed, in the shape of Offer.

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
    return {"suggestions": [each.model_dump() for each in suggestions], "question": offer.question}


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
