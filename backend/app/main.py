"""
Kafka AI Agent — FastAPI application factory.
"""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from app.core.config import settings
from app.core.auth import get_current_user
from app.core.database import init_indexes, close_connections
from app.api import analytics, chat, conversations, dashboard, memory, status
from app.api.auth_routes import router as auth_router
from app.api.google_oauth import router as google_oauth_router

limiter = Limiter(key_func=get_remote_address)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure local data dirs still exist (for ChromaDB, legacy)
    settings.memory_file_path.parent.mkdir(parents=True, exist_ok=True)
    settings.memory_db_path.mkdir(parents=True, exist_ok=True)

    # Initialize MongoDB indexes
    await init_indexes()

    yield

    # Cleanup
    await close_connections()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Kafka AI Agent",
        version="2.0.0",
        description="Multi-user AI agent with Gmail, Calendar, Drive, Docs, Sheets, Contacts, and web search.",
        lifespan=lifespan,
    )

    # The frontend authenticates with Bearer tokens (Authorization header), not
    # cookies, so allow_credentials is intentionally False — keeping it off also
    # avoids the wildcard-origin pitfall and CSRF risk.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "PATCH"],
        allow_headers=["Authorization", "Content-Type"],
    )

    app.state.limiter = limiter
    app.add_exception_handler(
        RateLimitExceeded,
        lambda req, exc: JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Try again shortly."}),
    )

    # Public routes (no auth required)
    app.include_router(auth_router)
    app.include_router(status.router)
    # Google OAuth — callback is public, other endpoints use per-function Depends
    app.include_router(google_oauth_router)

    # Protected routes (require JWT auth)
    protected = [chat.router, memory.router, analytics.router, dashboard.router, conversations.router]
    for r in protected:
        r.dependencies = [Depends(get_current_user)]
        app.include_router(r)

    return app


app = create_app()
