from sqlalchemy import UniqueConstraint, CheckConstraint
import uuid

from sqlalchemy import (
    Column,
    String,
    Integer,
    Float,
    Boolean,
    Text,
    ForeignKey,
    JSON,
    DateTime,
    func
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


# -----------------------------
# Restaurant Model
# -----------------------------

class Restaurant(Base):
    __tablename__ = "restaurants"

    id = Column(String, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    city = Column(String(100), nullable=False)
    cuisine = Column(String(100), nullable=False)
    description = Column(Text, nullable=False)
    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)
    rating = Column(Float, nullable=False)
    open_hours = Column(String(255), nullable=False)
    is_open = Column(Boolean, nullable=False)
    price_band = Column(Integer, nullable=False)

    dishes = relationship("Dish", back_populates="restaurant")
    carts = relationship("Cart", back_populates="restaurant")



# -----------------------------
# Dish Model
# -----------------------------
class Dish(Base):
    __tablename__ = "dishes"

    id = Column(String, primary_key=True, index=True)
    restaurant_id = Column(
        String,
        ForeignKey("restaurants.id"),
        nullable=False
    )
    name = Column(String(255), nullable=False)
    veg_type = Column(String(50), nullable=False)
    jain_friendly = Column(Boolean, nullable=False)
    spice_level = Column(Integer, nullable=False)
    allergens = Column(JSON, nullable=False)
    price = Column(Integer, nullable=False)
    prep_minutes = Column(Integer, nullable=False)
    rating = Column(Float, nullable=False)

    restaurant = relationship("Restaurant", back_populates="dishes")


# -----------------------------
# User Model
# -----------------------------
class User(Base):
    __tablename__ = "users"

    id = Column(
        String,
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    profile = relationship(
        "UserProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan"
    )
    carts = relationship("Cart", back_populates="user")
    orders = relationship("Order", back_populates="user")

# -----------------------------
# User Profile Model
# -----------------------------
class UserProfile(Base):
    __tablename__ = "user_profiles"

    id = Column(
        String,
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    user_id = Column(
        String,
        ForeignKey("users.id"),
        unique=True,
        nullable=False
    )

    diet = Column(String(50), nullable=False)
    allergens = Column(JSON, nullable=False, default=list)
    city = Column(String(100), nullable=False)
    address = Column(Text, nullable=True)
    budget = Column(Integer, nullable=False, default=500)

    user = relationship("User", back_populates="profile")


# -----------------------------
# Cart Model
# -----------------------------
class Cart(Base):
    __tablename__ = "carts"

    id = Column(
        String,
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    user_id = Column(
        String,
        ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    restaurant_id = Column(
        String,
        ForeignKey("restaurants.id"),
        nullable=False
    )

    status = Column(
        String(20),
        nullable=False,
        default="active"
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    user = relationship("User", back_populates="carts")
    restaurant = relationship("Restaurant", back_populates="carts")

    items = relationship(
        "CartItem",
        back_populates="cart",
        cascade="all, delete-orphan"
    )


# -----------------------------
# Cart Item Model
# -----------------------------
class CartItem(Base):
    __tablename__ = "cart_items"

    id = Column(
        String,
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    cart_id = Column(
        String,
        ForeignKey("carts.id"),
        nullable=False,
        index=True
    )

    dish_id = Column(
        String,
        ForeignKey("dishes.id"),
        nullable=False
    )

    quantity = Column(
        Integer,
        nullable=False,
        default=1
    )

    unit_price = Column(
        Integer,
        nullable=False
    )

    cart = relationship("Cart", back_populates="items")
    dish = relationship("Dish")

    __table_args__ = (
    UniqueConstraint(
        "cart_id",
        "dish_id",
        name="uq_cart_dish"
    ),
    CheckConstraint(
        "quantity >= 1",
        name="check_cart_item_quantity"
    ),
    CheckConstraint(
        "unit_price >= 0",
        name="check_cart_item_price"
    )
)


# -----------------------------
# Order Model
# -----------------------------

class Order(Base):
    __tablename__ = "orders"

    id = Column(
        String,
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    user_id = Column(
        String,
        ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    restaurant_id = Column(
        String,
        ForeignKey("restaurants.id"),
        nullable=False
    )

    cart_id = Column(
        String,
        ForeignKey("carts.id"),
        nullable=False,
        unique=True
    )

    status = Column(
        String(30),
        nullable=False,
        default="PLACED"
    )

    total = Column(
        Integer,
        nullable=False
    )

    delivery_address = Column(
        Text,
        nullable=False
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    user = relationship("User", back_populates="orders")
    restaurant = relationship("Restaurant")
    cart = relationship("Cart")
    conversation_references = relationship(
        "OrderConversationReference",
        back_populates="order",
        cascade="all, delete-orphan",
    )

    items = relationship(
        "OrderItem",
        back_populates="order",
        cascade="all, delete-orphan"
    )


class OrderConversationReference(Base):
    __tablename__ = "order_conversation_references"

    order_id = Column(
        String,
        ForeignKey("orders.id", ondelete="CASCADE"),
        primary_key=True,
    )
    session_id = Column(String(100), primary_key=True)
    user_id = Column(
        String,
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    order = relationship("Order", back_populates="conversation_references")


# -----------------------------
# Order Item Model
# -----------------------------

class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(
        String,
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    order_id = Column(
        String,
        ForeignKey("orders.id"),
        nullable=False,
        index=True
    )

    dish_id = Column(
        String,
        ForeignKey("dishes.id"),
        nullable=False
    )

    dish_name = Column(
        String(255),
        nullable=False
    )

    quantity = Column(
        Integer,
        nullable=False
    )

    unit_price = Column(
        Integer,
        nullable=False
    )

    order = relationship("Order", back_populates="items")
    dish = relationship("Dish")

    __table_args__ = (
        CheckConstraint(
            "quantity >= 1",
            name="check_order_item_quantity"
        ),
        CheckConstraint(
            "unit_price >= 0",
            name="check_order_item_price"
        )
    )


# -----------------------------
# Order Confirmation Model
# -----------------------------

class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"

    id = Column(
        String,
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    user_id = Column(
        String,
        ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    cart_id = Column(
        String,
        ForeignKey("carts.id"),
        nullable=False
    )

    cart_fingerprint = Column(
        String(64),
        nullable=False
    )

    total = Column(
        Integer,
        nullable=False
    )

    expires_at = Column(
        DateTime(timezone=True),
        nullable=False
    )

    used_at = Column(
        DateTime(timezone=True),
        nullable=True
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )
