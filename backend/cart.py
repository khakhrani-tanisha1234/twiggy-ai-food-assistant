
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Cart, CartItem, Dish, Restaurant, User
from backend.auth import get_current_user


router = APIRouter(
    prefix="/cart",
    tags=["Shopping Cart"]
)


# -----------------------------
# Request schema
# -----------------------------

class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=1, le=20)

# -----------------------------
# Response schema
# -----------------------------

class AddToCartResponse(BaseModel):
    message: str
    cart_id: str
    restaurant_id: str
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: int
    line_total: int
    cart_subtotal: int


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
# Add dish to cart
# -----------------------------

@router.post("/add", response_model=AddToCartResponse)
def add_to_cart(
    data: AddToCartRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    # 1. Get user's profile
    profile = current_user.profile

    if not profile:
        raise HTTPException(
            status_code=404,
            detail="User profile not found."
        )

    # 2. Find dish
    dish = db.query(Dish).filter(
        Dish.id == data.dish_id
    ).first()

    if not dish:
        raise HTTPException(
            status_code=404,
            detail="Dish not found."
        )

    # 3. Find restaurant
    restaurant = db.query(Restaurant).filter(
        Restaurant.id == dish.restaurant_id
    ).first()

    if not restaurant:
        raise HTTPException(
            status_code=404,
            detail="Restaurant not found."
        )

    if not restaurant.is_open:
        raise HTTPException(
            status_code=400,
            detail="This restaurant is currently closed."
        )

    # 4. Check dietary restrictions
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

    if dish.veg_type not in allowed_diets[diet]:
        raise HTTPException(
            status_code=403,
            detail="This dish does not match your dietary preference."
        )

    if diet == "jain" and not dish.jain_friendly:
        raise HTTPException(
            status_code=403,
            detail="This dish is not marked Jain-friendly."
        )

    # 5. Check allergens
    user_allergens = {
        normalize_allergen(item)
        for item in (profile.allergens or [])
    }

    if user_allergens:
        if not isinstance(dish.allergens, list) or not dish.allergens:
            raise HTTPException(
                status_code=403,
                detail="Allergen information is unavailable for this dish."
            )

        dish_allergens = {
            normalize_allergen(item)
            for item in dish.allergens
        }

        if user_allergens.intersection(dish_allergens):
            raise HTTPException(
                status_code=403,
                detail="This dish contains an allergen from your profile."
            )

    # 6. Find active cart
    cart = db.query(Cart).filter(
        Cart.user_id == current_user.id,
        Cart.status == "active"
    ).first()

    # 7. Create cart if it doesn't exist
    if not cart:
        cart = Cart(
            user_id=current_user.id,
            restaurant_id=restaurant.id,
            status="active"
        )

        db.add(cart)
        db.flush()

    # 8. Prevent multiple restaurants in one cart
    elif cart.restaurant_id != restaurant.id:
        raise HTTPException(
            status_code=409,
            detail=(
                "Your cart already contains items from another "
                "restaurant. Please finish or clear your current cart first."
            )
        )

    # 9. Check whether dish is already in cart
    cart_item = db.query(CartItem).filter(
        CartItem.cart_id == cart.id,
        CartItem.dish_id == dish.id
    ).first()

    if cart_item:
        cart_item.quantity += data.quantity
    else:
        cart_item = CartItem(
            cart_id=cart.id,
            dish_id=dish.id,
            quantity=data.quantity,
            unit_price=dish.price
        )

        db.add(cart_item)

    db.flush()
    prospective_subtotal = sum(
        item.quantity * item.unit_price
        for item in db.query(CartItem).filter(CartItem.cart_id == cart.id).all()
    )
    if prospective_subtotal > profile.budget:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"This would exceed your default food budget of ₹{profile.budget}.",
        )

    # 10. Save changes
    try:
        db.commit()
        db.refresh(cart_item)
        db.refresh(cart)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not add dish to cart."
        )

    # 11. Calculate cart subtotal
    cart_items = db.query(CartItem).filter(
        CartItem.cart_id == cart.id
    ).all()

    cart_subtotal = sum(
        item.quantity * item.unit_price
        for item in cart_items
    )

    return AddToCartResponse(
        message="Dish added to cart successfully!",
        cart_id=cart.id,
        restaurant_id=restaurant.id,
        dish_id=dish.id,
        dish_name=dish.name,
        quantity=cart_item.quantity,
        unit_price=cart_item.unit_price,
        line_total=cart_item.quantity * cart_item.unit_price,
        cart_subtotal=cart_subtotal
    )

# -----------------------------
# Cart item response
# -----------------------------

class CartItemResponse(BaseModel):
    id: str
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: int
    line_total: int


# -----------------------------
# Complete cart response
# -----------------------------

class CartResponse(BaseModel):
    cart_id: str
    restaurant_id: str
    restaurant_name: str
    items: list[CartItemResponse]
    total_items: int
    subtotal: int

# -----------------------------
# View active cart
# -----------------------------

@router.get("", response_model=CartResponse)
def view_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    # Find the user's active cart
    cart = db.query(Cart).filter(
        Cart.user_id == current_user.id,
        Cart.status == "active"
    ).first()

    if not cart:
        raise HTTPException(
            status_code=404,
            detail="No active cart found."
        )

    # Get restaurant details
    restaurant = db.query(Restaurant).filter(
        Restaurant.id == cart.restaurant_id
    ).first()

    if not restaurant:
        raise HTTPException(
            status_code=404,
            detail="Restaurant not found."
        )

    # Get cart items
    cart_items = db.query(CartItem).filter(
        CartItem.cart_id == cart.id
    ).all()

    items = []
    subtotal = 0
    total_items = 0

    for item in cart_items:

        line_total = item.quantity * item.unit_price

        items.append(
            CartItemResponse(
                id=item.id,
                dish_id=item.dish_id,
                dish_name=item.dish.name,
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=line_total
            )
        )

        subtotal += line_total
        total_items += item.quantity

    return CartResponse(
        cart_id=cart.id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=items,
        total_items=total_items,
        subtotal=subtotal
    )


# -----------------------------
# Update cart item quantity
# -----------------------------

@router.patch("/items/{item_id}")
def update_cart_item(
    item_id: str,
    data: UpdateCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    # Find item belonging to this user's active cart
    cart_item = (
        db.query(CartItem)
        .join(Cart, CartItem.cart_id == Cart.id)
        .filter(
            CartItem.id == item_id,
            Cart.user_id == current_user.id,
            Cart.status == "active"
        )
        .first()
    )

    if not cart_item:
        raise HTTPException(
            status_code=404,
            detail="Cart item not found."
        )

    # Update quantity
    cart_item.quantity = data.quantity

    db.flush()
    subtotal = sum(
        item.quantity * item.unit_price
        for item in db.query(CartItem).filter(CartItem.cart_id == cart_item.cart_id).all()
    )
    if current_user.profile and subtotal > current_user.profile.budget:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"This would exceed your default food budget of ₹{current_user.profile.budget}.",
        )

    try:
        db.commit()
        db.refresh(cart_item)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not update cart item."
        )

    # Calculate updated subtotal
    cart_items = db.query(CartItem).filter(
        CartItem.cart_id == cart_item.cart_id
    ).all()

    subtotal = sum(
        item.quantity * item.unit_price
        for item in cart_items
    )

    return {
        "message": "Cart item quantity updated successfully!",
        "item_id": cart_item.id,
        "dish_id": cart_item.dish_id,
        "dish_name": cart_item.dish.name,
        "quantity": cart_item.quantity,
        "unit_price": cart_item.unit_price,
        "line_total": cart_item.quantity * cart_item.unit_price,
        "cart_subtotal": subtotal
    }

# -----------------------------
# Remove item from cart
# -----------------------------

@router.delete("/items/{item_id}")
def remove_cart_item(
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    # Find item belonging to the authenticated user's active cart
    cart_item = (
        db.query(CartItem)
        .join(Cart, CartItem.cart_id == Cart.id)
        .filter(
            CartItem.id == item_id,
            Cart.user_id == current_user.id,
            Cart.status == "active"
        )
        .first()
    )

    if not cart_item:
        raise HTTPException(
            status_code=404,
            detail="Cart item not found."
        )

    cart_id = cart_item.cart_id

    try:
        db.delete(cart_item)
        db.flush()

        # Calculate remaining cart subtotal
        remaining_items = db.query(CartItem).filter(
            CartItem.cart_id == cart_id
        ).all()

        subtotal = sum(
            item.quantity * item.unit_price
            for item in remaining_items
        )

        db.commit()

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not remove cart item."
        )

    return {
        "message": "Item removed from cart successfully!",
        "cart_id": cart_id,
        "remaining_items": sum(
            item.quantity for item in remaining_items
        ),
        "subtotal": subtotal
    }
