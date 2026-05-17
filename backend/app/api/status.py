import httpx
from fastapi import APIRouter
from app.core.config import settings

router = APIRouter(tags=["status"])


@router.get("/status")
def get_status():
    """Check if the Ollama backend is reachable."""
    try:
        tags_url = settings.ollama_url.replace("/api/chat", "/api/tags")
        resp = httpx.get(tags_url, timeout=5.0)
        resp.raise_for_status()
        return {"status": "online", "model": settings.ollama_model}
    except Exception:
        return {"status": "offline", "model": settings.ollama_model}
