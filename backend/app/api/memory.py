from fastapi import APIRouter, Depends
from app.core.auth import get_current_user
from app.tools.memory import clear_memory

router = APIRouter(tags=["memory"])


@router.delete("/memory")
async def wipe_memory(user: dict = Depends(get_current_user)):
    """Clear all server-side memory for the current user (ChromaDB + MongoDB)."""
    user_id = str(user["_id"])
    clear_memory(user_id)
    return {"status": "memory cleared"}
