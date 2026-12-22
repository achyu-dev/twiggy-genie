"""Rules the database enforces by itself, whatever the code above it does."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import Base
from app.enums import City, Diet, OrderStatus, TokenKind, VegType
from app.models import (
    Cart,
    CartItem,
    Confirmation,
    Dish,
    Order,
    OrderEvent,
    OrderItem,
    Profile,
    Restaurant,
    Token,
    User,
)


@pytest.fixture
def user(session: Session) -> User:
    user = User(email="asha@example.com", profile=Profile(diet=Diet.JAIN, allergens=["peanut"], city=City.PUNE))
    session.add(user)
    session.flush()
    return user


@pytest.fixture
def dish(session: Session) -> Dish:
    restaurant = Restaurant(
        id="R1", name="Test Kitchen", city=City.PUNE, cuisine="Healthy", description="", lat=18.5, lng=73.8,
        rating=4, open_hours="10:00-23:00", is_open=True, price_band=1,
    )  # fmt: skip
    dish = Dish(
        id="D1", restaurant=restaurant, name="Idli", veg_type=VegType.VEG, jain_friendly=True, spice_level=0,
        allergens=[], price=100, prep_minutes=10, rating=4,
    )  # fmt: skip
    session.add(dish)
    session.flush()
    return dish


def confirmation(user: User) -> Confirmation:
    return Confirmation(
        id=uuid.uuid4(),
        user_id=user.id,
        cart_hash="hash",
        total=100,
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )


def order(user: User, confirmed: Confirmation) -> Order:
    return Order(
        user_id=user.id, restaurant_id="R1", confirmation_id=confirmed.id, total=100, address="Pune", eta_minutes=20,
        items=[OrderItem(dish_id="D1", name="Idli", price=100, quantity=1)],
        events=[OrderEvent(status=OrderStatus.PLACED)],
    )  # fmt: skip


def refuses(session: Session, row: Base, constraint: str) -> None:
    session.add(row)
    with pytest.raises(IntegrityError, match=constraint):
        session.flush()


def test_unknown_allergen_is_refused(session: Session) -> None:
    profile = Profile(diet=Diet.VEG, allergens=["peanuts"], city=City.PUNE)
    refuses(session, User(profile=profile), "ck_profiles_allergens_known")


def test_email_is_unique_and_lowercase(session: Session, user: User) -> None:
    with session.begin_nested() as savepoint:
        refuses(session, User(email="Asha@example.com"), "ck_users_email_lowercase")
        savepoint.rollback()
    refuses(session, User(email=user.email), "uq_users_email")


def test_token_hash_is_unique(session: Session, user: User) -> None:
    session.add(Token(user_id=user.id, kind=TokenKind.MCP, token_hash="same"))
    session.flush()
    refuses(session, Token(user_id=user.id, kind=TokenKind.MCP, token_hash="same"), "uq_tokens_token_hash")


def test_user_has_one_cart(session: Session, user: User) -> None:
    session.add(Cart(user_id=user.id))
    session.flush()
    refuses(session, Cart(user_id=user.id), "uq_carts_user_id")


def test_cart_quantity_must_be_positive(session: Session, user: User, dish: Dish) -> None:
    cart = Cart(user_id=user.id, items=[CartItem(dish_id=dish.id, quantity=0)])
    refuses(session, cart, "ck_cart_items_quantity_positive")


@pytest.mark.usefixtures("dish")
def test_one_confirmation_can_only_make_one_order(session: Session, user: User) -> None:
    confirmed = confirmation(user)
    session.add(confirmed)
    session.flush()
    session.add(order(user, confirmed))
    session.flush()
    refuses(session, order(user, confirmed), "uq_orders_confirmation_id")


@pytest.mark.usefixtures("dish")
def test_deleting_a_user_deletes_everything_they_own(session: Session, user: User) -> None:
    confirmed = confirmation(user)
    cart = Cart(user_id=user.id, items=[CartItem(dish_id="D1", quantity=1)])
    session.add_all([confirmed, cart, Token(user_id=user.id, kind=TokenKind.SESSION, token_hash="hash")])
    session.flush()
    session.add(order(user, confirmed))
    session.flush()

    session.delete(user)
    session.flush()

    for table in (Profile, Token, Cart, CartItem, Confirmation, Order, OrderItem, OrderEvent):
        assert session.scalar(select(func.count()).select_from(table)) == 0, table.__name__
    assert session.get(Dish, "D1") is not None
