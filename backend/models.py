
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
