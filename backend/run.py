"""
Entry point — starts the Kafka AI Agent backend.

Usage:
    python run.py

Or with hot-reload for development:
    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
"""
import uvicorn
from app.core.config import settings

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=True,
        reload_excludes=["secrets/*", "data/*", "frontend/*", "*.json"],
    )
