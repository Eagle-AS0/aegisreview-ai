from fastapi import APIRouter

from app.core.config import settings

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/features")
def get_features() -> dict[str, bool]:
    return {
        "ai_analysis_available": settings.ai_available,
        "static_analysis_available": True,
    }
