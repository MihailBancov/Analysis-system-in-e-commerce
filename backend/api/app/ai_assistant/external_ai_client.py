from __future__ import annotations

import json
from fastapi import HTTPException, status

from app.config import settings

def extract_search_filters(user_message: str) -> dict:
    api_key = settings.gemini_api_key or settings.ai_external_api_key
    model = settings.gemini_model or settings.ai_external_model or "gemini-2.5-flash"

    if not api_key:
        return {}

    try:
        from google import genai
    except ImportError:
        return {}

    prompt = (
        "Extract search parameters from the user's request.\n"
        "Return ONLY valid JSON without markdown wrapping.\n"
        "Keys to include:\n"
        '- "query": string (core product name/features, e.g. "iphone 15 pro", leave empty if none)\n'
        '- "brand": string or null\n'
        '- "category": string or null\n'
        '- "max_price": number or null\n'
        '- "min_price": number or null\n\n'
        f"User request: '{user_message}'\n"
    )

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(model=model, contents=prompt)
        text = getattr(response, "text", "") or ""
        text = text.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            if len(lines) >= 3:
                text = "\n".join(lines[1:-1])
        return json.loads(text.strip())
    except Exception as e:
        print(f"Failed to extract filters: {e}")
        return {}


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
