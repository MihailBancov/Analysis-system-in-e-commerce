from __future__ import annotations

from fastapi import APIRouter, Depends

from app.ai_assistant.schemas import AssistantRecommendRequest, AssistantRecommendResponse
from app.ai_assistant.service import recommend_products_with_external_ai
from app.api.routes.auth import get_current_user
from app.db import get_db_connection

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.post("/recommend", response_model=AssistantRecommendResponse)
def recommend_products(
    payload: AssistantRecommendRequest,
    connection: object = Depends(get_db_connection),
    current_user: dict = Depends(get_current_user),
) -> AssistantRecommendResponse:
    assert connection is not None
    return recommend_products_with_external_ai(
        payload=payload,
        connection=connection,
    )
