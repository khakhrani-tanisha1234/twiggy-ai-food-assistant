import hashlib
import json
import secrets

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import (
    Cart,
    CartItem,
    Dish,
    Restaurant,
    Order,
    OrderItem,
    OrderConversationReference,
    OrderConfirmation,
    User
)
from backend.auth import get_current_user


router = APIRouter(
    prefix="/orders",
    tags=["Order Management"]
)


# -----------------------------
# Preview response schema
# -----------------------------

class OrderPreviewResponse(BaseModel):
    message: str
    confirmation_id: str
    cart_id: str
    restaurant_name: str
    delivery_address: str
    items: list[dict]
    total_items: int
    subtotal: int
    total: int
    expires_at: datetime
    requires_additional_confirmation: bool


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    user_confirmed: bool
    high_value_confirmed: bool = False
    session_id: str | None = Field(default=None, min_length=1, max_length=100)


class PlaceOrderResponse(BaseModel):
    message: str
    order_id: str
    restaurant_id: str
    status: str
    restaurant_name: str
    total: int
    delivery_address: str
    created_at: datetime

class OrderStatusResponse(BaseModel):
    message: str
    order_id: str
    status: str

class TrackOrderResponse(BaseModel):
    message: str
    order_id: str
    restaurant_id: str
    status: str
    restaurant_name: str
    total: int
    delivery_address: str
    created_at: datetime
    items: list[dict]


class OrderListItem(BaseModel):
    order_id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    total: int
    delivery_address: str
    created_at: datetime


class OrderListResponse(BaseModel):
    orders: list[OrderListItem]
    total: int
    limit: int
    offset: int


class CancelOrderResponse(BaseModel):
    message: str
    order_id: str
    status: str
# -----------------------------
# Cart fingerprint
# -----------------------------

def generate_cart_fingerprint(cart, cart_items):
    cart_data = {
        "cart_id": cart.id,
        "restaurant_id": cart.restaurant_id,
        "items": [
            {
                "item_id": item.id,
                "dish_id": item.dish_id,
                "quantity": item.quantity,
                "unit_price": item.unit_price
            }
            for item in sorted(cart_items, key=lambda x: x.id)
        ]
    }

    serialized_data = json.dumps(
        cart_data,
        sort_keys=True
    )

    return hashlib.sha256(
        serialized_data.encode("utf-8")
    ).hexdigest()


def normalize_allergen(value: str) -> str:
    normalized = value.strip().lower().replace("-", "_")
    return {
        "peanuts": "peanut",
        "tree nuts": "tree_nut",
        "tree_nuts": "tree_nut",
        "milk": "dairy",
    }.get(normalized, normalized)


def validate_cart_safety(profile, cart_items):
    allowed = {
        "veg": {"veg"},
        "jain": {"veg"},
        "eggetarian": {"veg", "egg"},
        "nonveg": {"veg", "egg", "nonveg"},
    }
    diet = profile.diet.lower()
    if diet not in allowed:
        raise HTTPException(status_code=400, detail="Unsupported dietary preference.")

    user_allergens = {normalize_allergen(v) for v in (profile.allergens or [])}
    for item in cart_items:
        dish = item.dish
        if dish.veg_type not in allowed[diet]:
            raise HTTPException(status_code=403, detail="Cart contains a dish that violates your diet.")
        if diet == "jain" and not dish.jain_friendly:
            raise HTTPException(status_code=403, detail="Cart contains a dish that is not Jain-friendly.")
        if user_allergens:
            if not isinstance(dish.allergens, list) or not dish.allergens:
                raise HTTPException(status_code=403, detail="Allergen information is unavailable for a cart dish.")
            dish_allergens = {normalize_allergen(v) for v in dish.allergens}
            if user_allergens.intersection(dish_allergens):
                raise HTTPException(status_code=403, detail="Cart contains a dish with a restricted allergen.")


# -----------------------------
# Preview order API
# -----------------------------

@router.post(
    "/preview",
    response_model=OrderPreviewResponse
)
def preview_order(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    # 1. Retrieve user's active cart
    cart = db.query(Cart).filter(
        Cart.user_id == current_user.id,
        Cart.status == "active"
    ).first()

    if not cart:
        raise HTTPException(
            status_code=404,
            detail="No active cart found."
        )

    # 2. Retrieve cart items
    cart_items = db.query(CartItem).filter(
        CartItem.cart_id == cart.id
    ).all()

    if not cart_items:
        raise HTTPException(
            status_code=400,
            detail="Your cart is empty."
        )

    profile = current_user.profile
    if not profile:
        raise HTTPException(status_code=404, detail="User profile not found.")
    validate_cart_safety(profile, cart_items)

    # 3. Retrieve restaurant
    restaurant = db.query(Restaurant).filter(
        Restaurant.id == cart.restaurant_id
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

    # 4. Retrieve delivery address
    profile = current_user.profile

    if not profile or not profile.address or not profile.address.strip():
        raise HTTPException(
            status_code=400,
            detail="Please add a delivery address to your profile."
        )

    validate_cart_safety(profile, cart_items)

    # 5. Calculate order total
    items = []
    subtotal = 0
    total_items = 0

    for item in cart_items:
        line_total = item.quantity * item.unit_price

        items.append({
            "dish_id": item.dish_id,
            "dish_name": item.dish.name,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
            "line_total": line_total
        })

        subtotal += line_total
        total_items += item.quantity

    total = subtotal

    if total > profile.budget:
        raise HTTPException(
            status_code=400,
            detail=f"This order exceeds your default food budget of ₹{profile.budget}.",
        )

    # 6. Generate cart fingerprint
    fingerprint = generate_cart_fingerprint(
        cart,
        cart_items
    )

    # 7. Generate temporary confirmation ID
    confirmation_id = secrets.token_urlsafe(32)

    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=10
    )

    confirmation = OrderConfirmation(
        id=confirmation_id,
        user_id=current_user.id,
        cart_id=cart.id,
        cart_fingerprint=fingerprint,
        total=total,
        expires_at=expires_at
    )

    try:
        db.add(confirmation)
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not create order confirmation."
        )

    # 8. Return order preview
    return OrderPreviewResponse(
        message="Order preview generated successfully. Please review before placing your order.",
        confirmation_id=confirmation_id,
        cart_id=cart.id,
        restaurant_name=restaurant.name,
        delivery_address=profile.address,
        items=items,
        total_items=total_items,
        subtotal=subtotal,
        total=total,
        expires_at=expires_at,
        requires_additional_confirmation=(total > 2000)
    )


# -----------------------------
# Place order API
# -----------------------------

@router.post("/place", response_model=PlaceOrderResponse)
def place_order(
    data: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    session_id = data.session_id.strip() if data.session_id is not None else None
    if data.session_id is not None and not session_id:
        raise HTTPException(status_code=422, detail="session_id must not be blank.")

    if not data.user_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Explicit user approval is required to place an order."
        )

    # Lock confirmation row to prevent simultaneous reuse.
    confirmation = (
        db.query(OrderConfirmation)
        .filter(
            OrderConfirmation.id == data.confirmation_id,
            OrderConfirmation.user_id == current_user.id
        )
        .with_for_update()
        .first()
    )

    if not confirmation:
        raise HTTPException(
            status_code=404,
            detail="Invalid confirmation ID."
        )

    now = datetime.now(timezone.utc)
    expires_at = confirmation.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if confirmation.used_at is not None:
        raise HTTPException(
            status_code=409,
            detail="This confirmation ID has already been used."
        )

    if expires_at <= now:
        raise HTTPException(
            status_code=400,
            detail="Confirmation ID has expired. Preview your order again."
        )

    # Lock the cart and verify ownership/status.
    cart = (
        db.query(Cart)
        .filter(
            Cart.id == confirmation.cart_id,
            Cart.user_id == current_user.id,
            Cart.status == "active"
        )
        .with_for_update()
        .first()
    )

    if not cart:
        raise HTTPException(
            status_code=400,
            detail="The cart is no longer active. Preview your order again."
        )

    cart_items = (
        db.query(CartItem)
        .filter(CartItem.cart_id == cart.id)
        .order_by(CartItem.id)
        .all()
    )

    if not cart_items:
        raise HTTPException(
            status_code=400,
            detail="Your cart is empty."
        )

    # Detect changes made after preview.
    current_fingerprint = generate_cart_fingerprint(
        cart,
        cart_items
    )

    if current_fingerprint != confirmation.cart_fingerprint:
        raise HTTPException(
            status_code=409,
            detail="Your cart changed after preview. Please preview again."
        )

    # Recalculate total from the cart.
    total = sum(
        item.quantity * item.unit_price
        for item in cart_items
    )

    if total != confirmation.total:
        raise HTTPException(
            status_code=409,
            detail="Order total changed. Please preview again."
        )

    # Orders above ₹2,000 require an additional explicit approval.
    if total > 2000 and not data.high_value_confirmed:
        raise HTTPException(
            status_code=400,
            detail="This order exceeds ₹2,000. Additional confirmation is required."
        )

    restaurant = db.query(Restaurant).filter(
        Restaurant.id == cart.restaurant_id
    ).first()

    if not restaurant or not restaurant.is_open:
        raise HTTPException(
            status_code=400,
            detail="Restaurant is unavailable or closed."
        )

    profile = current_user.profile

    if not profile or not profile.address or not profile.address.strip():
        raise HTTPException(
            status_code=400,
            detail="A valid delivery address is required."
        )

    # Create order and preserve item details at order time.
    order = Order(
        user_id=current_user.id,
        restaurant_id=restaurant.id,
        cart_id=cart.id,
        status="PLACED",
        total=total,
        delivery_address=profile.address
    )

    try:
        db.add(order)
        db.flush()

        for item in cart_items:
            db.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=item.dish_id,
                    dish_name=item.dish.name,
                    quantity=item.quantity,
                    unit_price=item.unit_price
                )
            )

        if session_id is not None:
            db.add(OrderConversationReference(
                order_id=order.id,
                user_id=current_user.id,
                session_id=session_id,
            ))

        confirmation.used_at = now
        cart.status = "ordered"

        db.commit()
        db.refresh(order)

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not place order. Please try again."
        )

    return PlaceOrderResponse(
        message="Order placed successfully!",
        order_id=order.id,
        restaurant_id=restaurant.id,
        status=order.status,
        restaurant_name=restaurant.name,
        total=order.total,
        delivery_address=order.delivery_address,
        created_at=order.created_at,
    )


@router.get("", response_model=OrderListResponse)
def list_orders(
    status_filter: str | None = Query(default=None, alias="status"),
    active_only: bool = False,
    session_id: str | None = Query(default=None, min_length=1, max_length=100),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    allowed_statuses = {
        "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY",
        "DELIVERED", "CANCELLED",
    }
    if status_filter is not None:
        status_filter = status_filter.strip().upper()
        if status_filter not in allowed_statuses:
            raise HTTPException(status_code=422, detail="Unsupported order status.")
        if active_only:
            raise HTTPException(
                status_code=422,
                detail="status cannot be combined with active_only.",
            )
    if session_id is not None:
        session_id = session_id.strip()
        if not session_id:
            raise HTTPException(status_code=422, detail="session_id must not be blank.")

    query = db.query(Order).filter(Order.user_id == current_user.id)
    if session_id is not None:
        query = query.join(
            OrderConversationReference,
            OrderConversationReference.order_id == Order.id,
        ).filter(
            OrderConversationReference.user_id == current_user.id,
            OrderConversationReference.session_id == session_id,
        )
    if status_filter is not None:
        query = query.filter(Order.status == status_filter)
    elif active_only:
        query = query.filter(Order.status.notin_(("DELIVERED", "CANCELLED")))

    total = query.count()
    orders = (
        query.order_by(Order.created_at.desc(), Order.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return OrderListResponse(
        orders=[
            OrderListItem(
                order_id=order.id,
                restaurant_id=order.restaurant.id,
                restaurant_name=order.restaurant.name,
                status=order.status,
                total=order.total,
                delivery_address=order.delivery_address,
                created_at=order.created_at,
            )
            for order in orders
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/{order_id}/simulate-next-status",
             response_model=OrderStatusResponse)
def simulate_next_status(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.user_id == current_user.id
    ).first()

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found."
        )

    status_flow = [
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED"
    ]

    if order.status not in status_flow:
        raise HTTPException(
            status_code=400,
            detail="This order cannot be advanced."
        )

    current_index = status_flow.index(order.status)

    if current_index == len(status_flow) - 1:
        raise HTTPException(
            status_code=400,
            detail="Order is already delivered."
        )

    order.status = status_flow[current_index + 1]

    db.commit()
    db.refresh(order)

    return {
        "message": "Order status updated successfully!",
        "order_id": order.id,
        "status": order.status
    }
@router.get("/{order_id}/track", response_model=TrackOrderResponse)
def track_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.user_id == current_user.id
    ).first()

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found."
        )

    return {
        "message": "Order tracking details retrieved successfully!",
        "order_id": order.id,
        "restaurant_id": order.restaurant_id,
        "status": order.status,
        "restaurant_name": order.restaurant.name,
        "total": order.total,
        "delivery_address": order.delivery_address,
        "created_at": order.created_at,
        "items": [
            {
                "dish_id": item.dish_id,
                "dish_name": item.dish_name,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "line_total": item.quantity * item.unit_price,
            }
            for item in order.items
        ],
    }

@router.post("/{order_id}/cancel", response_model=CancelOrderResponse)
def cancel_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.user_id == current_user.id
    ).with_for_update().first()

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found."
        )

    if order.status not in ["PLACED", "ACCEPTED"]:
        raise HTTPException(
            status_code=400,
            detail=f"Order cannot be cancelled when status is {order.status}."
        )

    order.status = "CANCELLED"

    db.commit()
    db.refresh(order)

    return {
        "message": "Order cancelled successfully!",
        "order_id": order.id,
        "status": order.status
    }