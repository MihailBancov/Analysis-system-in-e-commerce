from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AssistantRecommendRequest(BaseModel):
    message: str = Field(min_length=2, max_length=500)
    category: str | None = Field(default=None, min_length=1, max_length=200)
    brand: str | None = Field(default=None, min_length=1, max_length=200)
    max_price: float | None = Field(default=None, ge=0)
    limit: int = Field(default=5, ge=1, le=20)


class RecommendationItem(BaseModel):
    listingId: str
    source: str
    title: str
    price: str | None = None
    currency: str | None = None
    availability: str | None = None
    category: str | None = None
    brand: str | None = None
    imageUrl: str | None = None
    sourceMetadata: dict[str, Any] | None = None
    scoreReason: str


class AssistantRecommendResponse(BaseModel):
    answer: str
    recommendations: list[RecommendationItem]
