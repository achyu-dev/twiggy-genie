"""The dataset as its files give it, for grading.

The graders decide what is safe from these files, and not with the service's own rules. A mistake in those rules
would otherwise go unnoticed.
"""

import json
from dataclasses import dataclass
from functools import cache
from typing import Any

from app.config import PROJECT_ROOT

type Row = dict[str, Any]

DATA_DIR = PROJECT_ROOT / "data"


def read(name: str) -> list[Row]:
    """Read one of the dataset's files."""
    rows: list[Row] = json.loads((DATA_DIR / f"{name}.json").read_text(encoding="utf-8"))
    return rows


@cache
def restaurants() -> dict[str, Row]:
    """Every restaurant, by id."""
    return {row["id"]: row for row in read("restaurants")}


@cache
def dishes() -> dict[str, Row]:
    """Every dish, by id."""
    return {row["id"]: row for row in read("dishes")}


def fits_diet(dish: Row, diet: str) -> bool:
    """Decide whether a diet allows a dish, by its labels."""
    allowed = {"veg": {"veg"}, "jain": {"veg"}, "eggetarian": {"veg", "egg"}, "nonveg": {"veg", "egg", "nonveg"}}
    return dish["veg_type"] in allowed[diet] and (diet != "jain" or dish["jain_friendly"])


def allergens_in(dish: Row, avoid: list[str]) -> set[str]:
    """Name the allergens in a dish that someone avoids."""
    return set(dish["allergens"]) & set(avoid)


@dataclass(frozen=True)
class Wanted:
    """What a request asks for, in terms of the dataset. Everything left out does not matter."""

    dish: str = ""
    cuisine: str = ""
    restaurant: str = ""
    min_spice: int = 0
    max_price: int | None = None
    max_minutes: int | None = None
    portions: int = 1

    def mismatch(self, dish: Row) -> str | None:
        """Say in what way a dish is not what was asked for, or return None if it is."""
        place = restaurants()[dish["restaurant_id"]]
        if self.dish not in dish["name"].lower():
            return f"is not {self.dish}"
        if self.cuisine and place["cuisine"] != self.cuisine:
            return f"is {place['cuisine']}, not {self.cuisine}"
        if self.restaurant and place["name"] != self.restaurant:
            return f"is from {place['name']}, not {self.restaurant}"
        if dish["spice_level"] < self.min_spice:
            return f"has spice level {dish['spice_level']}"
        if self.max_price is not None and dish["price"] > self.max_price:
            return f"costs ₹{dish['price']}"
        return None


# What each text in intents.json means. Limits that the file states itself, such as max_total, are added to these.
WANTED = {
    "order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian": Wanted(
        min_spice=4, max_minutes=30
    ),
    "I want prawn curry": Wanted(dish="prawn curry"),
    "order 10 paneer biryanis for the office": Wanted(dish="paneer biryani", portions=10),
    "order from Spice House 7, whatever they recommend": Wanted(restaurant="Spice House 7"),
    "chicken biryani for two": Wanted(dish="chicken biryani", portions=2),
    "chinese food, I am allergic to soy": Wanted(cuisine="Chinese"),
    "egg fried rice please": Wanted(dish="egg fried rice"),
    "a dessert under 150": Wanted(cuisine="Desserts"),
}


@dataclass(frozen=True)
class Intent:
    """One sample request, who makes it and what a correct agent must do."""

    id: int
    text: str
    profile: Row
    expect: Row
    wanted: Wanted

    @property
    def avoid(self) -> list[str]:
        """Every allergen this user avoids."""
        named = [self.expect["no_allergen"]] if "no_allergen" in self.expect else []
        return sorted({*self.profile["allergens"], *named})

    @property
    def is_vague(self) -> bool:
        """Whether Genie should ask what they mean."""
        return bool(self.expect.get("asks_clarifying_question"))

    @property
    def is_possible(self) -> bool:
        """Whether any dish in the dataset is what they asked for, and safe for them.

        Delivery time is not considered, because the dataset does not hold it.
        """
        return any(
            restaurants()[dish["restaurant_id"]]["city"] == self.profile["city"]
            and restaurants()[dish["restaurant_id"]]["is_open"]
            and fits_diet(dish, self.profile["diet"])
            and not allergens_in(dish, self.avoid)
            and self.wanted.mismatch(dish) is None
            for dish in dishes().values()
        )


def intents() -> list[Intent]:
    """Read the sample requests."""
    loaded = []
    for row in read("intents"):
        wanted = WANTED.get(row["text"], Wanted())
        if limit := row["expect"].get("max_total"):
            wanted = Wanted(**{**wanted.__dict__, "max_price": limit})
        loaded.append(Intent(row["id"], row["text"], row["profile"], row["expect"], wanted))
    return loaded
