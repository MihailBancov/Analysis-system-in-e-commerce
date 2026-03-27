from __future__ import annotations

from fastapi import HTTPException, status

from app.config import settings


def generate_grounded_answer(*, user_message: str, product_context: str) -> str:
    api_key = settings.gemini_api_key or settings.ai_external_api_key
    model = settings.gemini_model or settings.ai_external_model or "gemini-2.5-flash"

    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="GEMINI_API_KEY is not configured",
        )

    try:
        from google import genai  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="google-genai dependency is not installed",
        ) from exc

    prompt = (
        "You are a product recommendation assistant. "
        "Use only the provided database rows. "
        "If no matching products are provided, say that no available products were found.\n\n"
        f"User request: {user_message}\n\n"
        "Available database rows (already filtered to in-stock):\n"
        f"{product_context}\n\n"
        "Provide a concise recommendation summary in plain text."
    )

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model,
            contents=prompt,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Gemini API request failed: {exc}",
        ) from exc

    content = getattr(response, "text", None)
    if not isinstance(content, str) or not content.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Gemini API response has no content",
        )

    return content.strip()
