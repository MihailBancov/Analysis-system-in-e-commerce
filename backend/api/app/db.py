from __future__ import annotations

from collections.abc import Generator

from fastapi import HTTPException, status

from app.config import settings

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - dependency/runtime guard
    psycopg = None  # type: ignore[assignment]
    dict_row = None  # type: ignore[assignment]


def get_db_connection() -> Generator[object, None, None]:
    if psycopg is None or dict_row is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database driver is not installed",
        )

    dsn = settings.parser_database_url
    if not dsn:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="PARSER_DATABASE_URL is not configured",
        )

    with psycopg.connect(dsn, row_factory=dict_row) as connection:
        yield connection
