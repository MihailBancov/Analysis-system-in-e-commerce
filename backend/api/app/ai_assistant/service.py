from __future__ import annotations

import re
from typing import Any

from app.ai_assistant.external_ai_client import generate_grounded_answer
from app.ai_assistant.schemas import AssistantRecommendRequest, AssistantRecommendResponse, RecommendationItem

PRICE_NUMERIC_SQL = """
CASE
    WHEN (data_json->>'price') ~ '^[0-9]+(\\.[0-9]+)?$'
    THEN (data_json->>'price')::numeric
    ELSE NULL
END
""".strip()


def _extract_max_price(text: str) -> float | None:
    lowered = text.lower()
    patterns = [
        r"(?:under|below|less than|up to)\s+(\d+(?:[\.,]\d+)?)",
        r"(?:до|не дороже|менее|до\s*)\s*(\d+(?:[\.,]\d+)?)",
        r"<=\s*(\d+(?:[\.,]\d+)?)",
    ]
    for pattern in patterns:
        match = re.search(pattern, lowered)
        if match:
            return float(match.group(1).replace(",", "."))
    return None


def _extract_search_terms(text: str) -> list[str]:
    lowered = text.lower()
    raw_terms = re.findall(r"[a-zа-я0-9]+", lowered)
    stop_words = {
        "under",
        "below",
        "less",
        "than",
        "up",
        "to",
        "до",
        "не",
        "дороже",
        "менее",
        "recommend",
        "recommendation",
        "recomend",
        "recomand",
        "show",
        "me",
    }

    terms: list[str] = []
    for term in raw_terms:
        if term in stop_words:
            continue
        if term.isdigit():
            continue
        if len(term) < 2:
            continue
        terms.append(term)

    unique_terms: list[str] = []
    seen: set[str] = set()
    for term in terms:
        if term in seen:
            continue
        seen.add(term)
        unique_terms.append(term)
    return unique_terms


def _normalize_product_row(row: dict[str, Any], query_text: str) -> RecommendationItem:
    data = dict(row.get("data_json") or {})
    title = str(row.get("title") or data.get("title") or "Untitled")

    score_reason = "Matched your request"
    if query_text and query_text.lower() in title.lower():
        score_reason = "Title strongly matches your request"
    elif str(data.get("category") or "").strip():
        score_reason = "Category and availability match your request"

    return RecommendationItem(
        listingId=str(row["listing_id"]),
        source=str(row.get("source") or data.get("source") or "unknown"),
        title=title,
        price=(None if data.get("price") is None else str(data.get("price"))),
        currency=(None if data.get("currency") is None else str(data.get("currency"))),
        availability=(None if data.get("availability") is None else str(data.get("availability"))),
        category=(None if data.get("category") is None else str(data.get("category"))),
        brand=(None if data.get("brand") is None else str(data.get("brand"))),
        imageUrl=(None if data.get("imageUrl") is None else str(data.get("imageUrl"))),
        sourceMetadata=(data.get("sourceMetadata") if isinstance(data.get("sourceMetadata"), dict) else None),
        scoreReason=score_reason,
    )


def recommend_products_with_external_ai(
    *,
    payload: AssistantRecommendRequest,
    connection: object,
) -> AssistantRecommendResponse:
    max_price = payload.max_price
    inferred_max_price = _extract_max_price(payload.message)
    if max_price is None and inferred_max_price is not None:
        max_price = inferred_max_price

    q = payload.message.strip()
    search_terms = _extract_search_terms(q)
    where_clauses: list[str] = ["lower(COALESCE(data_json->>'availability', '')) = 'in_stock'"]
    params: list[Any] = []

    if search_terms:
        term_filters: list[str] = []
        for term in search_terms:
            term_filters.append(
                "(lower(title) LIKE %s OR lower(COALESCE(data_json->>'category', '')) LIKE %s OR lower(COALESCE(data_json->>'brand', '')) LIKE %s)"
            )
            like_value = f"%{term}%"
            params.extend([like_value, like_value, like_value])
        where_clauses.append(f"({' OR '.join(term_filters)})")

    if payload.category:
        where_clauses.append("lower(COALESCE(data_json->>'category', '')) = %s")
        params.append(payload.category.strip().lower())

    if payload.brand:
        where_clauses.append("lower(COALESCE(data_json->>'brand', '')) = %s")
        params.append(payload.brand.strip().lower())

    if max_price is not None:
        where_clauses.append(f"({PRICE_NUMERIC_SQL}) <= %s")
        params.append(max_price)

    where_sql = f" WHERE {' AND '.join(where_clauses)}"
    sql = (
        "SELECT listing_id, source, title, data_json, last_updated_at "
        f"FROM listings{where_sql} "
        f"ORDER BY ({PRICE_NUMERIC_SQL}) ASC NULLS LAST, last_updated_at DESC "
        "LIMIT %s"
    )

    with connection.cursor() as cursor:
        cursor.execute(sql, [*params, payload.limit])
        rows = cursor.fetchall()

    recommendations = [_normalize_product_row(row, q) for row in rows]

    if not recommendations:
        return AssistantRecommendResponse(
            answer="No available products found for your request.",
            recommendations=[],
        )

    product_context = "\n".join(
        [
            (
                f"- title: {item.title}; source: {item.source}; price: {item.price or '-'} {item.currency or ''}; "
                f"category: {item.category or '-'}; brand: {item.brand or '-'}; availability: {item.availability or 'in_stock'}"
            )
            for item in recommendations
        ]
    )

    answer = generate_grounded_answer(user_message=payload.message, product_context=product_context)
    return AssistantRecommendResponse(answer=answer, recommendations=recommendations)
