"""Which meal it is time for in India, and what people eat then."""

from datetime import UTC, datetime, timedelta, timezone
from enum import StrEnum

# India has one time zone and no summer time, so this needs no time zone database
INDIA = timezone(timedelta(hours=5, minutes=30))


class Meal(StrEnum):
    """The meals of a day. The values can follow "for" in a sentence."""

    BREAKFAST = "breakfast"
    LUNCH = "lunch"
    SNACK = "an evening snack"
    DINNER = "dinner"
    LATE = "a late-night bite"


# The hour at which each meal starts. Before the first, it is still late at night
STARTS = ((5, Meal.BREAKFAST), (11, Meal.LUNCH), (16, Meal.SNACK), (19, Meal.DINNER), (23, Meal.LATE))

# Dishes from the dataset, by the start of their names. Every city sells at least one for each meal
DISHES = {
    Meal.BREAKFAST: ("Idli", "Masala Dosa", "Mysore Masala Dosa", "Medu Vada", "Rava Upma", "Aloo Paratha"),
    Meal.LUNCH: ("Veg Thali", "Lemon Rice", "Chole Bhature", "Jeera Rice", "Quinoa Salad", "Veg Dum Biryani"),
    Meal.SNACK: ("Bhel Puri", "Pani Puri", "Pav Bhaji", "Vada Pav", "Dabeli", "Sprouts Chaat", "Medu Vada"),
    Meal.DINNER: ("Paneer", "Dal Makhani", "Kadai Paneer", "Butter Chicken", "Millet Khichdi", "Masala Dosa"),
    Meal.LATE: ("Veg Hakka Noodles", "Schezwan Fried Rice", "Chocolate Brownie", "Gulab Jamun", "Masala Dosa"),
}


def india_now() -> datetime:
    """Tell the time in India, whatever the server's clock is set to."""
    return datetime.now(UTC).astimezone(INDIA)


def meal_at(moment: datetime) -> Meal:
    """Decide which meal it is time for."""
    hour = moment.astimezone(INDIA).hour
    return next((meal for start, meal in reversed(STARTS) if hour >= start), Meal.LATE)
