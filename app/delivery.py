"""How long a delivery takes: the kitchen's prep time, then the ride to the user."""

import math
from typing import TYPE_CHECKING, NamedTuple

from app.enums import City

if TYPE_CHECKING:
    from app.models import Profile, Restaurant

EARTH_RADIUS_KM = 6371
# Roads are longer than a straight line, by about this much in cities
ROAD_FACTOR = 1.3
RIDER_SPEED_KMH = 25
# Well past the edge of every city we serve, but enough to catch a wrong location
MAX_KM_FROM_CENTRE = 50


class Point(NamedTuple):
    """A place on the map."""

    lat: float
    lng: float


CITY_CENTRES = {
    City.BENGALURU: Point(12.9716, 77.5946),
    City.CHENNAI: Point(13.0827, 80.2707),
    City.DELHI: Point(28.6139, 77.2090),
    City.HYDERABAD: Point(17.3850, 78.4867),
    City.MUMBAI: Point(19.0760, 72.8777),
    City.PUNE: Point(18.5204, 73.8567),
}


def distance_km(start: Point, end: Point) -> float:
    """Measure the straight-line distance, following the curve of the Earth."""
    lat1, lng1, lat2, lng2 = map(math.radians, (*start, *end))
    half_chord = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(half_chord))


def delivery_point(profile: Profile) -> Point:
    """Where to deliver: the user's own location, or their city's centre if they gave none."""
    if profile.lat is None or profile.lng is None:
        return CITY_CENTRES[profile.city]
    return Point(profile.lat, profile.lng)


def travel_minutes(restaurant: Restaurant, profile: Profile) -> int:
    """How long the ride takes, rounded up so that a promised time is not too early."""
    distance = distance_km(Point(restaurant.lat, restaurant.lng), delivery_point(profile))
    return math.ceil(distance * ROAD_FACTOR / RIDER_SPEED_KMH * 60)
