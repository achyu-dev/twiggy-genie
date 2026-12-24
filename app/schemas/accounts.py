"""What the account endpoints accept and return."""

import uuid
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)
from pydantic.config import JsonDict

from app.allergens import normalise_allergens
from app.delivery import CITY_CENTRES, MAX_KM_FROM_CENTRE, Point, distance_km
from app.enums import Allergen, City, Diet
from app.schemas.common import UtcTime

type Email = Annotated[EmailStr, AfterValidator(str.lower)]
type Budget = Annotated[int, Field(gt=0, le=100_000, description="Usual spending limit for an order, in rupees")]


def _normalise(value: object) -> object:
    """Normalise a list of names, and leave anything else for Pydantic to reject."""
    if isinstance(value, list) and all(isinstance(name, str) for name in value):
        return normalise_allergens(value)
    return value


# Not a `type` alias: FastAPI would not see that it is a list, and would read only one query parameter
Allergens = Annotated[
    list[Allergen], BeforeValidator(_normalise), Field(description='Common names work too, such as "peanuts"')
]


# Shown in /docs, which would otherwise suggest values such as a location at the South Pole
EXAMPLE_RULES: JsonDict = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}
EXAMPLE_PROFILE: JsonDict = {**EXAMPLE_RULES, "address": "12 MG Road", "lat": 12.9756, "lng": 77.6050}
EXAMPLE_LOGIN: JsonDict = {"email": "asha@example.com", "password": "a good password"}


class FoodRules(BaseModel):
    """What a user can eat, where they are and what they usually spend."""

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={"example": EXAMPLE_RULES},
    )

    diet: Diet
    allergens: Allergens = []
    city: City
    budget: Budget | None = None


class ProfileData(FoodRules):
    """A full profile. Without coordinates, delivery times are measured from the city's centre."""

    address: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)] | None = None
    lat: Annotated[float, Field(ge=-90, le=90)] | None = None
    lng: Annotated[float, Field(ge=-180, le=180)] | None = None

    @model_validator(mode="after")
    def check_coordinates(self) -> Self:
        """Refuse half a location."""
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Give both lat and lng, or neither.")
        return self


class ProfileInput(ProfileData):
    """A profile someone is saving. Checked more strictly than one already stored, which must stay readable."""

    model_config = ConfigDict(json_schema_extra={"example": EXAMPLE_PROFILE})

    @model_validator(mode="after")
    def check_location_is_in_city(self) -> Self:
        """Refuse a location far from the city, because nothing could be delivered there in time."""
        if self.lat is not None and self.lng is not None:
            distance = distance_km(Point(self.lat, self.lng), CITY_CENTRES[self.city])
            if distance > MAX_KM_FROM_CENTRE:
                raise ValueError(
                    f"lat and lng are {distance:,.0f} km from {self.city.value}. "
                    "Correct them, or leave both out to use the city's centre."
                )
        return self


class SignUp(BaseModel):
    """A new account. The profile is part of it, so no user ever exists without food rules."""

    model_config = ConfigDict(json_schema_extra={"example": {**EXAMPLE_LOGIN, "profile": EXAMPLE_PROFILE}})

    email: Email
    password: Annotated[str, Field(min_length=8, max_length=128)]
    profile: ProfileInput


class LogIn(BaseModel):
    """Login details."""

    model_config = ConfigDict(json_schema_extra={"example": EXAMPLE_LOGIN})

    email: Email
    password: Annotated[str, Field(max_length=128)]


class Account(BaseModel):
    """The logged-in user."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str | None
    profile: ProfileData


class NewToken(BaseModel):
    """A name to recognise an MCP token by."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class TokenInfo(BaseModel):
    """An MCP token, without its secret value."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str | None
    created_at: UtcTime


class CreatedToken(TokenInfo):
    """A new MCP token. This is the only time its value is shown."""

    token: str


class EvalToken(BaseModel):
    """A token for a test user."""

    token: str
