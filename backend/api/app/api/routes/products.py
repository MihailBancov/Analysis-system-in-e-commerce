from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.db import get_db_connection

router = APIRouter(prefix="/products", tags=["products"])

PRICE_NUMERIC_SQL = """
CASE
    WHEN (data_json->>'price') ~ '^[0-9]+(\\.[0-9]+)?$'
    THEN (data_json->>'price')::numeric
    ELSE NULL
END
""".strip()

CATEGORY_CANONICAL_SQL = """
CASE
    WHEN lower(COALESCE(data_json->>'category', '')) ~ '(смартфон|телефон|планшет)'
        THEN 'Смартфоны и планшеты'
    WHEN lower(COALESCE(data_json->>'category', '')) ~ '(ноутбук|пк|моноблок)'
        THEN 'Ноутбуки и ПК'
    WHEN lower(COALESCE(data_json->>'category', '')) ~ '(аудио|наушник|саундбар|колонк|гарнитур)'
        THEN 'Аудио'
    WHEN lower(COALESCE(data_json->>'category', '')) ~ '(стираль|сушиль|холодиль|духов|пылесос|бытовая)'
        THEN 'Бытовая техника'
    WHEN lower(COALESCE(data_json->>'category', '')) ~ '(умные часы|браслет)'
        THEN 'Умные часы и браслеты'
    WHEN lower(COALESCE(data_json->>'category', '')) ~ '(гейминг|игров)'
        THEN 'Гейминг'
    WHEN lower(COALESCE(data_json->>'category', '')) ~ '(фото|видео)'
        THEN 'Фото и видео'
    WHEN trim(COALESCE(data_json->>'category', '')) = ''
        THEN 'Без категории'
    ELSE trim(COALESCE(data_json->>'category', ''))
END
""".strip()


def _row_to_product(row: dict[str, Any]) -> dict[str, Any]:
    payload = dict(row.get("data_json") or {})
    payload.setdefault("listingId", row["listing_id"])
    payload.setdefault("source", row["source"])
    payload.setdefault("title", row["title"])
    payload.setdefault("lastUpdatedAt", row["last_updated_at"])
    return payload


def _build_products_where(
    *,
    source: str | None,
    q: str | None,
    category: str | None,
    brand: str | None,
    availability: str | None,
    min_price: float | None,
    max_price: float | None,
    has_darwin: bool | None,
    has_enter: bool | None,
    has_bomba: bool | None,
) -> tuple[str, list[Any]]:
    where_clauses: list[str] = []
    parameters: list[Any] = []

    if source:
        where_clauses.append("source = %s")
        parameters.append(source)

    if q:
        where_clauses.append("lower(title) LIKE %s")
        parameters.append(f"%{q.strip().lower()}%")

    if category:
        where_clauses.append(f"lower(({CATEGORY_CANONICAL_SQL})) = %s")
        parameters.append(category.strip().lower())

    if brand:
        where_clauses.append("lower(COALESCE(data_json->>'brand', '')) = %s")
        parameters.append(brand.strip().lower())

    if availability:
        where_clauses.append("lower(COALESCE(data_json->>'availability', '')) = %s")
        parameters.append(availability.strip().lower())

    if min_price is not None:
        where_clauses.append(f"({PRICE_NUMERIC_SQL}) >= %s")
        parameters.append(min_price)

    if max_price is not None:
        where_clauses.append(f"({PRICE_NUMERIC_SQL}) <= %s")
        parameters.append(max_price)

    if has_darwin is True:
        where_clauses.append("(data_json->'sourceMetadata'->'marketplaceUrls'->>'darwin') IS NOT NULL")
    elif has_darwin is False:
        where_clauses.append("(data_json->'sourceMetadata'->'marketplaceUrls'->>'darwin') IS NULL")

    if has_enter is True:
        where_clauses.append("(data_json->'sourceMetadata'->'marketplaceUrls'->>'enter') IS NOT NULL")
    elif has_enter is False:
        where_clauses.append("(data_json->'sourceMetadata'->'marketplaceUrls'->>'enter') IS NULL")

    if has_bomba is True:
        where_clauses.append("(data_json->'sourceMetadata'->'marketplaceUrls'->>'bomba') IS NOT NULL")
    elif has_bomba is False:
        where_clauses.append("(data_json->'sourceMetadata'->'marketplaceUrls'->>'bomba') IS NULL")

    where_sql = f" WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    return where_sql, parameters


@router.get("")
def list_products(
    source: str | None = Query(default=None, pattern="^(darwin|enter|bomba)$"),
    q: str | None = Query(default=None, min_length=1, max_length=200),
    category: str | None = Query(default=None, min_length=1, max_length=200),
    brand: str | None = Query(default=None, min_length=1, max_length=200),
    availability: str | None = Query(default=None, pattern="^(in_stock|out_of_stock|unknown)$"),
    min_price: float | None = Query(default=None, ge=0),
    max_price: float | None = Query(default=None, ge=0),
    has_darwin: bool | None = Query(default=None),
    has_enter: bool | None = Query(default=None),
    has_bomba: bool | None = Query(default=None),
    sort: str = Query(default="updated_desc", pattern="^(updated_desc|price_asc|price_desc)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    connection: object = Depends(get_db_connection),
) -> dict[str, Any]:
    assert connection is not None

    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="min_price must be less than or equal to max_price",
        )

    where_sql, parameters = _build_products_where(
        source=source,
        q=q,
        category=category,
        brand=brand,
        availability=availability,
        min_price=min_price,
        max_price=max_price,
        has_darwin=has_darwin,
        has_enter=has_enter,
        has_bomba=has_bomba,
    )

    order_sql_by_sort = {
        "updated_desc": "last_updated_at DESC, source ASC",
        "price_asc": f"({PRICE_NUMERIC_SQL}) ASC NULLS LAST, last_updated_at DESC, source ASC",
        "price_desc": f"({PRICE_NUMERIC_SQL}) DESC NULLS LAST, last_updated_at DESC, source ASC",
    }
    order_sql = order_sql_by_sort[sort]

    list_sql = (
        "SELECT listing_id, source, title, data_json, last_updated_at "
        f"FROM listings{where_sql} "
        f"ORDER BY {order_sql} "
        "LIMIT %s OFFSET %s"
    )
    count_sql = f"SELECT COUNT(*) AS total FROM listings{where_sql}"

    with connection.cursor() as cursor:
        cursor.execute(count_sql, parameters)
        total_row = cursor.fetchone() or {"total": 0}

        cursor.execute(list_sql, [*parameters, limit, offset])
        rows = cursor.fetchall()

    return {
        "items": [_row_to_product(row) for row in rows],
        "pagination": {
            "total": int(total_row["total"]),
            "limit": limit,
            "offset": offset,
        },
    }


@router.get("/categories")
def list_categories(
    source: str | None = Query(default=None, pattern="^(darwin|enter|bomba)$"),
    q: str | None = Query(default=None, min_length=1, max_length=200),
    connection: object = Depends(get_db_connection),
) -> dict[str, Any]:
    assert connection is not None

    where_sql, parameters = _build_products_where(
        source=source,
        q=q,
        category=None,
        brand=None,
        availability=None,
        min_price=None,
        max_price=None,
        has_darwin=None,
        has_enter=None,
        has_bomba=None,
    )

    sql = (
        f"SELECT ({CATEGORY_CANONICAL_SQL}) AS category, COUNT(*) AS count "
        f"FROM listings{where_sql} "
        f"GROUP BY ({CATEGORY_CANONICAL_SQL}) "
        "ORDER BY count DESC, category ASC"
    )

    with connection.cursor() as cursor:
        cursor.execute(sql, parameters)
        rows = cursor.fetchall()

    items = [
        {
            "category": str(row["category"]),
            "count": int(row["count"]),
        }
        for row in rows
        if str(row["category"]).strip() and str(row["category"]).strip() != "Без категории"
    ]
    return {"items": items}


@router.get("/filters")
def get_filters(
    source: str | None = Query(default=None, pattern="^(darwin|enter|bomba)$"),
    q: str | None = Query(default=None, min_length=1, max_length=200),
    connection: object = Depends(get_db_connection),
) -> dict[str, Any]:
    assert connection is not None

    where_sql, parameters = _build_products_where(
        source=source,
        q=q,
        category=None,
        brand=None,
        availability=None,
        min_price=None,
        max_price=None,
        has_darwin=None,
        has_enter=None,
        has_bomba=None,
    )

    with connection.cursor() as cursor:
        cursor.execute(
            (
                "SELECT MIN(price_value) AS min_price, MAX(price_value) AS max_price "
                "FROM ("
                "SELECT "
                f"{PRICE_NUMERIC_SQL} AS price_value "
                f"FROM listings{where_sql}"
                ") prices"
            ),
            parameters,
        )
        price_row = cursor.fetchone() or {"min_price": None, "max_price": None}

        cursor.execute(
            (
                f"SELECT ({CATEGORY_CANONICAL_SQL}) AS value, COUNT(*) AS count "
                f"FROM listings{where_sql} "
                f"GROUP BY ({CATEGORY_CANONICAL_SQL}) "
                "ORDER BY count DESC, value ASC"
            ),
            parameters,
        )
        category_rows = cursor.fetchall()

        cursor.execute(
            (
                "SELECT COALESCE(data_json->>'brand', '') AS value, COUNT(*) AS count "
                f"FROM listings{where_sql} "
                "GROUP BY COALESCE(data_json->>'brand', '') "
                "ORDER BY count DESC, value ASC"
            ),
            parameters,
        )
        brand_rows = cursor.fetchall()

        cursor.execute(
            (
                "SELECT COALESCE(data_json->>'availability', 'unknown') AS value, COUNT(*) AS count "
                f"FROM listings{where_sql} "
                "GROUP BY COALESCE(data_json->>'availability', 'unknown') "
                "ORDER BY count DESC, value ASC"
            ),
            parameters,
        )
        availability_rows = cursor.fetchall()

    categories = [
        {"value": str(row["value"]), "count": int(row["count"])}
        for row in category_rows
        if str(row["value"]).strip()
    ]
    brands = [
        {"value": str(row["value"]), "count": int(row["count"])}
        for row in brand_rows
        if str(row["value"]).strip()
    ]
    availabilities = [
        {"value": str(row["value"]), "count": int(row["count"])}
        for row in availability_rows
        if str(row["value"]).strip()
    ]

    return {
        "categories": categories,
        "brands": brands,
        "availabilities": availabilities,
        "priceRange": {
            "min": float(price_row["min_price"]) if price_row["min_price"] is not None else None,
            "max": float(price_row["max_price"]) if price_row["max_price"] is not None else None,
        },
    }


@router.get("/{listing_id}")
def get_product(
    listing_id: str,
    connection: object = Depends(get_db_connection),
) -> dict[str, Any]:
    assert connection is not None

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT listing_id, source, title, data_json, last_updated_at
            FROM listings
            WHERE listing_id = %s
            LIMIT 1
            """,
            (listing_id,),
        )
        row = cursor.fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found",
        )

    return _row_to_product(row)
