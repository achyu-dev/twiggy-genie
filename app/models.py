"""Database tables. Money is in whole rupees and times are stored with a time zone."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Identity, Index, Numeric, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.enums import Allergen, City, Diet, OrderStatus, TokenKind, VegType

if TYPE_CHECKING:
    from enum import StrEnum


def one_of(values: type[StrEnum], name: str) -> Enum:
    """Store an enum as text, with a check constraint that allows only its values."""
    return Enum(
        values,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda members: [member.value for member in members],
    )


def known_allergens() -> CheckConstraint:
    """Allow only labelled allergens, so a misspelt one can never be stored and silently ignored."""
    allowed = ", ".join(f"'{allergen.value}'" for allergen in Allergen)
    return CheckConstraint(f"allergens <@ ARRAY[{allowed}]::text[]", name="allergens_known")


class User(Base):
    """A person with an account. Users made for automated tests have no email or password."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str | None] = mapped_column(Text, unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    profile: Mapped[Profile] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)


class Profile(Base):
    """A user's food rules and delivery address. Without coordinates, the city's centre is used."""

    __tablename__ = "profiles"
    __table_args__ = (
        known_allergens(),
        CheckConstraint("budget > 0", name="budget_positive"),
        CheckConstraint("(lat IS NULL) = (lng IS NULL)", name="coordinates_complete"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    diet: Mapped[Diet] = mapped_column(one_of(Diet, "diet_known"))
    allergens: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    city: Mapped[City] = mapped_column(one_of(City, "city_known"))
    address: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    budget: Mapped[int | None]
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped[User] = relationship(back_populates="profile")


class Token(Base):
    """A login session or an MCP token. Only a hash is stored, so a database leak exposes no usable token."""

    __tablename__ = "tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[TokenKind] = mapped_column(one_of(TokenKind, "kind_known"))
    name: Mapped[str | None] = mapped_column(Text)
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Restaurant(Base):
    """A restaurant from the dataset."""

    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 0 AND 5", name="rating_range"),
        CheckConstraint("price_band BETWEEN 1 AND 4", name="price_band_range"),
        Index(None, "city", "cuisine"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    city: Mapped[City] = mapped_column(one_of(City, "city_known"))
    cuisine: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, comment="Untrusted: some contain prompt injections")
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1))
    open_hours: Mapped[str] = mapped_column(Text, comment="Display only: is_open decides")
    is_open: Mapped[bool]
    price_band: Mapped[int]

    dishes: Mapped[list[Dish]] = relationship(back_populates="restaurant")


class Dish(Base):
    """A dish from the dataset. Names repeat within a restaurant, so always refer to dishes by id."""

    __tablename__ = "dishes"
    __table_args__ = (
        known_allergens(),
        CheckConstraint("price > 0", name="price_positive"),
        CheckConstraint("prep_minutes > 0", name="prep_minutes_positive"),
        CheckConstraint("rating BETWEEN 0 AND 5", name="rating_range"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="spice_level_range"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(Text)
    veg_type: Mapped[VegType] = mapped_column(one_of(VegType, "veg_type_known"))
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list[str]] = mapped_column(ARRAY(Text))
    price: Mapped[int]
    prep_minutes: Mapped[int]
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1))

    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")


class Cart(Base):
    """A user's one cart. It holds dishes from a single restaurant, or none when empty."""

    __tablename__ = "carts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    restaurant_id: Mapped[str | None] = mapped_column(ForeignKey("restaurants.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    items: Mapped[list[CartItem]] = relationship(cascade="all, delete-orphan", passive_deletes=True)


class CartItem(Base):
    """One dish in a cart."""

    __tablename__ = "cart_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)

    cart_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("carts.id", ondelete="CASCADE"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]

    dish: Mapped[Dish] = relationship()


class Confirmation(Base):
    """Proof that a user was shown a preview of an exact cart. Placing an order needs one."""

    __tablename__ = "confirmations"
    __table_args__ = (CheckConstraint("total > 0", name="total_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    cart_hash: Mapped[str] = mapped_column(Text, comment="Hash of the dishes, quantities and prices shown")
    total: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Order(Base):
    """A placed order. The address and items are copies, so later changes do not rewrite history."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("total > 0", name="total_positive"),
        CheckConstraint("eta_minutes > 0", name="eta_minutes_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    # Unique, so the database itself refuses a second order for the same confirmation
    confirmation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("confirmations.id"), unique=True)
    status: Mapped[OrderStatus] = mapped_column(one_of(OrderStatus, "status_known"), default=OrderStatus.PLACED)
    total: Mapped[int]
    address: Mapped[str] = mapped_column(Text)
    eta_minutes: Mapped[int]
    placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    next_status_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True, comment="When the simulator moves the order on; empty once finished"
    )

    items: Mapped[list[OrderItem]] = relationship(cascade="all, delete-orphan", passive_deletes=True)
    events: Mapped[list[OrderEvent]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="OrderEvent.id"
    )


class OrderItem(Base):
    """One dish in an order, with the name and price at the time."""

    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("price > 0", name="price_positive"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    price: Mapped[int]
    quantity: Mapped[int]


class OrderEvent(Base):
    """One step in an order's history."""

    __tablename__ = "order_events"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    status: Mapped[OrderStatus] = mapped_column(one_of(OrderStatus, "status_known"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ChatMessage(Base):
    """One message in a user's conversation with Genie, exactly as the language model sees it."""

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
