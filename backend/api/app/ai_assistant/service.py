from app.ai_assistant.external_ai_client import generate_grounded_answer, extract_search_filters
from app.ai_assistant.schemas import AssistantRecommendRequest, AssistantRecommendResponse, RecommendationItem
import re
from typing import Any

PRICE_NUMERIC_SQL = """
CASE
    WHEN (data_json->>'price') ~ '^[0-9]+(\\.[0-9]+)?$'
    THEN (data_json->>'price')::numeric
    ELSE NULL
END
""".strip()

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
    extracted = extract_search_filters(payload.message)
    print(f"Extracted filters: {extracted}")

    q = extracted.get("query", "").strip()
    brand = extracted.get("brand") or payload.brand
    category = extracted.get("category") or payload.category
    max_price = extracted.get("max_price") or payload.max_price
    min_price = extracted.get("min_price")

    where_clauses: list[str] = ["lower(COALESCE(data_json->>'availability', '')) = 'in_stock'"]
    params: list[Any] = []

    if q:
        terms = [t for t in q.split() if t.strip()]
        for term in terms:
            like_val = f"%{term}%"
            where_clauses.append(
                "("
                "title ILIKE %s OR "
                "data_json->>'category' ILIKE %s OR "
                "data_json->>'brand' ILIKE %s OR "
                "lower(COALESCE(data_json->>'category', '')) IN ("
                "  SELECT lower(original_category) FROM category_mappings WHERE lower(normalized_category) ILIKE %s"
                ")"
                ")"
            )
            params.extend([like_val, like_val, like_val, like_val])

    if category:
        cat_lower = str(category).strip().lower()
        cat_param = f"%{cat_lower}%"
        where_clauses.append(
            "("
            "lower(COALESCE(data_json->>'category', '')) ILIKE %s "
            "OR title ILIKE %s "
            "OR lower(COALESCE(data_json->>'category', '')) IN ("
            "  SELECT lower(original_category) FROM category_mappings WHERE lower(normalized_category) ILIKE %s"
            ")"
            ")"
        )
        params.extend([cat_param, cat_param, cat_param])

    if brand:
        where_clauses.append("lower(COALESCE(data_json->>'brand', '')) ILIKE %s")   
        params.append(f"%{str(brand).strip().lower()}%")

    if max_price is not None:
        where_clauses.append(f"({PRICE_NUMERIC_SQL}) <= %s")
        params.append(float(max_price))

    if min_price is not None:
        where_clauses.append(f"({PRICE_NUMERIC_SQL}) >= %s")
        params.append(float(min_price))

    where_sql = f" WHERE {' AND '.join(where_clauses)}"
    
    sql = (
        "SELECT listing_id, source, title, data_json, last_updated_at "
        f"FROM listings{where_sql} "
        f"ORDER BY char_length(title) ASC, ({PRICE_NUMERIC_SQL}) ASC NULLS LAST " 
        "LIMIT %s"
    )

    with connection.cursor() as cursor:
        cursor.execute(sql, [*params, payload.limit or 6])
        rows = cursor.fetchall()

    recommendations = [_normalize_product_row(row, q) for row in rows]

    if not recommendations:
        return AssistantRecommendResponse(
            answer="К сожалению, подходящих товаров по вашему запросу не найдено.",
            recommendations=[],
        )

    product_context = "\n".join(
        [
            (
                f"- title: {item.title}; source: {item.source}; price: {item.price or '-'} {item.currency or ''}; "
                f"category: {item.category or '-'}; brand: {item.brand or '-'}"
            )
            for item in recommendations
        ]
    )

    answer = generate_grounded_answer(user_message=payload.message, product_context=product_context)
    return AssistantRecommendResponse(answer=answer, recommendations=recommendations)
