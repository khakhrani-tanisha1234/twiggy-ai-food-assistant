from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Restaurant, Dish, User
from backend.auth import get_current_user


router = APIRouter(
    prefix="/restaurants",
    tags=["Restaurants"]
)


# -----------------------------
# Restaurant response
# -----------------------------

class RestaurantResponse(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    lat: float
    lng: float


# -----------------------------
# Dish response
# -----------------------------

class DishResponse(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float


# -----------------------------
# Allergen normalization
# -----------------------------

def normalize_allergen(allergen: str) -> str:
    value = allergen.strip().lower().replace("-", "_")

    aliases = {
        "peanuts": "peanut",
        "tree nuts": "tree_nut",
        "tree_nuts": "tree_nut",
        "milk": "dairy"
    }

    return aliases.get(value, value)


# -----------------------------
# Restaurant search API
# -----------------------------

@router.get("", response_model=list[RestaurantResponse])
def search_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = Query(default=None, ge=0, le=5),
    is_open: bool | None = None,
    vegetarian: bool | None = None,
    max_price_band: int | None = Query(default=None, ge=1, le=4),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    query = db.query(Restaurant)

    if city:
        query = query.filter(
            Restaurant.city.ilike(f"%{city.strip()}%")
        )

    if cuisine:
        query = query.filter(
            Restaurant.cuisine.ilike(f"%{cuisine.strip()}%")
        )

    if min_rating is not None:
        query = query.filter(
            Restaurant.rating >= min_rating
        )

    if is_open is not None:
        query = query.filter(
            Restaurant.is_open == is_open
        )

    if max_price_band is not None:
        query = query.filter(
            Restaurant.price_band <= max_price_band
        )

    if vegetarian:
        query = query.filter(
            Restaurant.id.in_(
                db.query(Dish.restaurant_id)
                .filter(Dish.veg_type.in_(["veg", "egg"]))
                .distinct()
            )
        )

    query = query.order_by(
        Restaurant.rating.desc(),
        Restaurant.name.asc()
    )

    return query.offset(offset).limit(limit).all()


# -----------------------------
# Restaurant menu API
# -----------------------------

@router.get(
    "/{restaurant_id}/menu",
    response_model=list[DishResponse]
)
def get_restaurant_menu(
    restaurant_id: str,
    max_price: int | None = Query(default=None, gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Check restaurant
    restaurant = db.query(Restaurant).filter(
        Restaurant.id == restaurant_id
    ).first()

    if not restaurant:
        raise HTTPException(
            status_code=404,
            detail="Restaurant not found."
        )

    # Retrieve user profile
    profile = current_user.profile

    if not profile:
        raise HTTPException(
            status_code=404,
            detail="User profile not found."
        )

    # Retrieve dishes
    dishes = db.query(Dish).filter(
        Dish.restaurant_id == restaurant_id
    ).order_by(Dish.name.asc()).all()

    # Get user's dietary preference
    diet = profile.diet.lower()

    allowed_diets = {
        "veg": ["veg"],
        "jain": ["veg"],
        "eggetarian": ["veg", "egg"],
        "nonveg": ["veg", "egg", "nonveg"]
    }

    if diet not in allowed_diets:
        raise HTTPException(
            status_code=400,
            detail="Unsupported dietary preference."
        )

    # Normalize user's allergens
    user_allergens = {
        normalize_allergen(allergen)
        for allergen in (profile.allergens or [])
    }

    filtered_dishes = []

    for dish in dishes:

        # Dietary filtering
        if dish.veg_type not in allowed_diets[diet]:
            continue

        # Jain-specific filtering
        if diet == "jain" and not dish.jain_friendly:
            continue

        # Price filtering
        if max_price is not None and dish.price > max_price:
            continue

        # Allergen filtering
        if user_allergens:

            dish_allergens = dish.allergens

            # Missing or empty declarations are treated as unknown.
            if not isinstance(dish_allergens, list) or not dish_allergens:
                continue

            normalized_dish_allergens = {
                normalize_allergen(allergen)
                for allergen in dish_allergens
            }

            # Exclude dishes containing any user allergen.
            if user_allergens.intersection(normalized_dish_allergens):
                continue

        filtered_dishes.append(dish)

    return filtered_dishes
