from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["root"])


@router.get("/")
def root() -> dict[str, str]:
    return {"service": "price-api", "message": "FastAPI backend is running"}
