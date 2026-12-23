import hashlib
import json
import secrets

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import (
    Cart,
    CartItem,
    Restaurant,
    Order,
    OrderItem,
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


class PlaceOrderResponse(BaseModel):
    message: str
    order_id: str
    status: str
    restaurant_name: str
    total: int
    delivery_address: str

class OrderStatusResponse(BaseModel):
    message: str
    order_id: str
    status: str

class TrackOrderResponse(BaseModel):
    message: str
    order_id: str
    status: str
    restaurant_name: str
    total: int
    delivery_address: str
    created_at: datetime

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

    if confirmation.used_at is not None:
        raise HTTPException(
            status_code=409,
            detail="This confirmation ID has already been used."
        )

    if confirmation.expires_at <= now:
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
        status=order.status,
        restaurant_name=restaurant.name,
        total=order.total,
        delivery_address=order.delivery_address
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
        "status": order.status,
        "restaurant_name": order.restaurant.name,
        "total": order.total,
        "delivery_address": order.delivery_address,
        "created_at": order.created_at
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