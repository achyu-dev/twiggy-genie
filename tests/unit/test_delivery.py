import pytest

from app.delivery import CITY_CENTRES, Point, delivery_point, distance_km, travel_minutes
from app.enums import City
from app.models import Profile, Restaurant


def test_distance_matches_a_known_one() -> None:
    # Bengaluru to Chennai is about 290 km in a straight line
    assert distance_km(CITY_CENTRES[City.BENGALURU], CITY_CENTRES[City.CHENNAI]) == pytest.approx(290, abs=3)
    assert distance_km(Point(12.9, 77.5), Point(12.9, 77.5)) == 0


def test_every_city_has_a_centre() -> None:
    assert set(CITY_CENTRES) == set(City)


def test_users_without_a_location_get_their_city_centre() -> None:
    assert delivery_point(Profile(city=City.PUNE)) == CITY_CENTRES[City.PUNE]
    assert delivery_point(Profile(city=City.PUNE, lat=18.6, lng=73.7)) == Point(18.6, 73.7)


@pytest.mark.parametrize(
    ("degrees_north", "minutes"),
    [
        (0, 0),
        # One degree of latitude is 111.19 km. 0.05 degrees is 5.56 km, times 1.3 at 25 km/h is 17.3 minutes
        (0.05, 18),
        (0.1, 35),
    ],
)
def test_travel_time_uses_road_distance_and_rounds_up(degrees_north: float, minutes: int) -> None:
    restaurant = Restaurant(lat=18.5 + degrees_north, lng=73.8)
    assert travel_minutes(restaurant, Profile(city=City.PUNE, lat=18.5, lng=73.8)) == minutes
