
from fastapi import FastAPI

from backend.auth import router as auth_router
from backend.restaurants import router as restaurant_router
from backend.cart import router as cart_router
from backend.orders import router as orders_router

app = FastAPI(
    title="Twiggy API",
    description="Commerce and authentication API for Twiggy",
    version="1.0.0"
)

# Register API routers
app.include_router(auth_router)
app.include_router(restaurant_router)
app.include_router(cart_router)
app.include_router(orders_router)

@app.get("/")
def home():
    return {
        "message": "Welcome to Twiggy API!"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy"
    }
