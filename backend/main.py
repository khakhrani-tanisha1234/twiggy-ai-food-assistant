
from fastapi import FastAPI

from backend.auth import router as auth_router

app = FastAPI(
    title="Twiggy API",
    description="Commerce and authentication API for Twiggy",
    version="1.0.0"
)

app.include_router(auth_router)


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
