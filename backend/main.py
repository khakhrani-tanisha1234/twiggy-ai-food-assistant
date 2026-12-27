
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.auth import router as auth_router
from backend.restaurants import router as restaurant_router
from backend.cart import router as cart_router
from backend.orders import router as orders_router
from genie.chat import router as genie_router
from mcp_server.server import mcp

mcp_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # The MCP routes are served by this app, so the MCP session manager must
    # run inside this app's lifespan (Vercel's Python runtime runs it).
    async with mcp.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy API",
    description="Commerce and authentication API for Twiggy",
    version="1.0.0",
    lifespan=lifespan,
)

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "GENIE_FRONTEND_ORIGINS",
        "http://127.0.0.1:5173,http://localhost:5173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# Register API routers
app.include_router(auth_router)
app.include_router(restaurant_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(genie_router)

# Serve the MCP Streamable HTTP endpoint at /mcp on the same deployment.
app.router.routes.extend(mcp_app.routes)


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
