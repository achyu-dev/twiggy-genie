"""What restaurant search and menus accept and return.

Restaurant descriptions are left out on purpose. They add nothing beyond the cuisine and city, and
some contain instructions aimed at AI assistants.
"""

from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.enums import City, VegType
from app.schemas.accounts import Allergens

type Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
type SpiceLevel = Annotated[int, Field(ge=0, le=5)]


class SortBy(StrEnum):
    """What to list first."""

    RATING = "rating"
    PRICE = "price"
    ETA = "eta"


class SearchFilters(BaseModel):
    """Every filter is optional, and a dish must pass all of the ones given.

    The user's own city, diet and allergens always apply as well. No filter can loosen them.
    """

    # A misspelt filter is an error, so it can never be ignored without the caller noticing
    model_config = ConfigDict(extra="forbid")

    query: Text | None = Field(None, description='A dish, restaurant or cuisine, such as "paneer biryani"')
    cuisine: Text | None = Field(
        None,
        description="Biryani, Chinese, Desserts, Healthy, North Indian, Seafood, South Indian or Street Food",
    )
    veg_only: bool = Field(False, description="Only vegetarian dishes, even if the user's diet allows more")
    avoid_allergens: Allergens = Field([], description="Allergens to avoid on top of those in the user's profile")
    max_price: int | None = Field(None, gt=0, description="Highest price of one dish, in rupees")
    min_rating: float | None = Field(None, ge=0, le=5, description="Lowest restaurant rating")
    max_eta_minutes: int | None = Field(None, gt=0, description="Longest time until delivery, including cooking")
    min_spice: SpiceLevel | None = Field(None, description="0 is not spicy and 5 is the hottest. Spicy starts at 4")
    max_spice: SpiceLevel | None = Field(None, description="Mild is up to 1")
    include_closed: bool = Field(False, description="Also list closed restaurants, which cannot take orders")
    sort_by: SortBy = Field(SortBy.RATING, description="Best rated, cheapest or fastest first")
    limit: int = Field(10, ge=1, le=20, description="Most restaurants to return")

    @model_validator(mode="after")
    def check_spice_range(self) -> Self:
        """Refuse a range that nothing can match."""
        if self.min_spice is not None and self.max_spice is not None and self.min_spice > self.max_spice:
            raise ValueError("min_spice cannot be above max_spice.")
        return self


class ProblemInfo(BaseModel):
    """One reason something cannot be ordered."""

    model_config = ConfigDict(from_attributes=True)

    code: str
    message: str


class RestaurantInfo(BaseModel):
    """A restaurant, as seen by one user."""

    id: str
    name: str
    city: City
    cuisine: str
    rating: float
    price_band: int = Field(description="1 is cheapest and 4 is most expensive")
    is_open: bool = Field(description="Whether it takes orders now. This decides, not open_hours")
    open_hours: str
    travel_minutes: int | None = Field(description="Ride to the user, or null if it does not deliver to their city")


class DishInfo(BaseModel):
    """A dish, as seen by one user."""

    id: str
    name: str
    price: int = Field(description="In rupees")
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    prep_minutes: int
    eta_minutes: int | None = Field(description="Cooking plus the ride, or null if it cannot be delivered")


class RestaurantMatch(RestaurantInfo):
    """A restaurant with the dishes that matched."""

    dishes: list[DishInfo] = Field(description="The best matches here. All are safe for this user")
    matching_dishes: int = Field(description="How many matched here, including any not listed")


class SearchResult(BaseModel):
    """Restaurants with at least one matching dish."""

    restaurants: list[RestaurantMatch]
    total_restaurants: int = Field(description="How many matched, including any not listed")
    available_cuisines: list[str] = Field(
        description="Every cuisine this user can order now, whatever the filters. What is missing here is not available"
    )


class MenuItem(DishInfo):
    """A dish on a menu, including ones this user cannot have."""

    can_order: bool
    problems: list[ProblemInfo] = Field(description="Why this user cannot have it")


class Menu(BaseModel):
    """A restaurant's full menu."""

    restaurant: RestaurantInfo
    can_order: bool = Field(description="Whether the restaurant can serve this user now")
    problems: list[ProblemInfo] = Field(description="Why it cannot")
    dishes: list[MenuItem]
