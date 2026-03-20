from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.db import get_db_connection

router = APIRouter(prefix="/sources", tags=["sources"])


@router.get("/freshness")
def list_source_freshness(connection: object = Depends(get_db_connection)) -> dict[str, Any]:
    assert connection is not None

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT source, last_updated_at
            FROM source_freshness
            ORDER BY source ASC
            """
        )
        rows = cursor.fetchall()

    freshness = {str(row["source"]): str(row["last_updated_at"]) for row in rows}
    return {"items": freshness}
