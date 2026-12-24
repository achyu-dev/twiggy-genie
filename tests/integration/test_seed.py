import json
from decimal import Decimal

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.enums import City, Diet
from app.models import Cart, CartItem, Dish, Profile, Restaurant, User
from scripts.seed import DATA_DIR, seed


def test_seed_loads_every_row_with_its_dataset_id(session: Session) -> None:
    session.execute(delete(Dish))
    session.execute(delete(Restaurant))
    assert seed(session.connection()) == {"restaurants": 120, "dishes": 3000}

    assert set(session.scalars(select(Restaurant.id))) == {f"R{n:03}" for n in range(1, 121)}
    assert set(session.scalars(select(Dish.id))) == {f"D{n:04}" for n in range(1, 3001)}


def test_seeded_dishes_equal_the_dataset(session: Session) -> None:
    seed(session.connection())

    stored = {dish.id: dish for dish in session.scalars(select(Dish))}
    for row in json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8")):
        dish = stored[row["id"]]
        assert dish.rating == Decimal(str(row.pop("rating")))
        assert {column: getattr(dish, column) for column in row} == row


def test_seeding_again_restores_values_and_keeps_user_data(session: Session) -> None:
    seed(session.connection())
    user = User(profile=Profile(diet=Diet.VEG, city=City.BENGALURU))
    session.add(user)
    session.flush()
    session.add(Cart(user_id=user.id, restaurant_id="R001", items=[CartItem(dish_id="D0001", quantity=2)]))
    session.execute(update(Dish).where(Dish.id == "D0001").values(price=1))
    session.commit()

    seed(session.connection())
    session.expire_all()

    assert session.scalar(select(func.count()).select_from(Dish)) == 3000
    assert session.get_one(Dish, "D0001").price == 343
    assert session.scalars(select(CartItem)).one().quantity == 2
