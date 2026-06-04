from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - optional dependency
    psycopg = None  # type: ignore[assignment]
    dict_row = None  # type: ignore[assignment]


@dataclass
class InMemoryListingRepository:
    listings: dict[str, dict] = field(default_factory=dict)
    source_freshness: dict[str, str] = field(default_factory=dict)

    def upsert_listing(self, listing_id: str, listing_data: dict, last_updated_at: str) -> dict:
        existing = self.listings.get(listing_id, {})
        merged = {**existing, **listing_data, "lastUpdatedAt": last_updated_at}
        self.listings[listing_id] = merged
        return merged

    def touch_source(self, source: str, last_updated_at: str) -> None:
        self.source_freshness[source] = last_updated_at

    def get_source_freshness(self, source: str) -> str | None:
        return self.source_freshness.get(source)

    def get_listing(self, listing_id: str) -> dict | None:
        return self.listings.get(listing_id)

    def get_listings_by_ids(self, listing_ids: list[str]) -> list[dict]:
        return [self.listings[listing_id] for listing_id in listing_ids if listing_id in self.listings]

    def search_listings(self, query: str) -> list[dict]:
        query_lower = query.lower()
        return [
            listing
            for listing in self.listings.values()
            if query_lower in str(listing.get("title") or listing.get("name", "")).lower()
        ]

    def find_listing_by_title(self, title: str) -> dict | None:
        lookup = title.strip().lower()
        if not lookup:
            return None
        for listing in self.listings.values():
            listing_title = str(listing.get("title") or listing.get("name") or "").strip().lower()
            if listing_title == lookup:
                return listing
        return None


class PostgreSQLListingRepository:
    def __init__(self, dsn: str) -> None:
        if psycopg is None:
            raise RuntimeError("PostgreSQL support requires psycopg. Install: pip install psycopg[binary]")
        self.dsn = dsn
        self._initialize_schema()

    def _connect(self):
        assert psycopg is not None
        assert dict_row is not None
        return psycopg.connect(self.dsn, row_factory=dict_row)

    def _initialize_schema(self) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS listings (
                        listing_id TEXT PRIMARY KEY,
                        source TEXT NOT NULL,
                        title TEXT NOT NULL,
                        data_json JSONB NOT NULL,
                        last_updated_at TEXT NOT NULL
                    )
                    """
                )
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS source_freshness (
                        source TEXT PRIMARY KEY,
                        last_updated_at TEXT NOT NULL
                    )
                    """
                )
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS category_mappings (
                        id SERIAL PRIMARY KEY,
                        original_category TEXT UNIQUE NOT NULL,
                        normalized_category TEXT NOT NULL
                    )
                    """
                )
            connection.commit()

    @property
    def source_freshness(self) -> dict[str, str]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT source, last_updated_at FROM source_freshness")
                rows = cursor.fetchall()
        return {str(row["source"]): str(row["last_updated_at"]) for row in rows}

    @property
    def listings(self) -> dict[str, dict]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT listing_id, data_json FROM listings")
                rows = cursor.fetchall()
        return {str(row["listing_id"]): dict(row["data_json"]) for row in rows}

    def upsert_listing(self, listing_id: str, listing_data: dict, last_updated_at: str) -> dict:
        merged = {**listing_data, "lastUpdatedAt": last_updated_at}
        source = str(merged.get("source", "unknown"))
        title = str(merged.get("title") or merged.get("name") or listing_id)

        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO listings(listing_id, source, title, data_json, last_updated_at)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT(listing_id) DO UPDATE SET
                        source=excluded.source,
                        title=excluded.title,
                        data_json=excluded.data_json,
                        last_updated_at=excluded.last_updated_at
                    """,
                    (listing_id, source, title, json.dumps(merged), last_updated_at),
                )
            connection.commit()
        return merged

    def touch_source(self, source: str, last_updated_at: str) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO source_freshness(source, last_updated_at)
                    VALUES (%s, %s)
                    ON CONFLICT(source) DO UPDATE SET last_updated_at=excluded.last_updated_at
                    """,
                    (source, last_updated_at),
                )
            connection.commit()

    def get_source_freshness(self, source: str) -> str | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT last_updated_at FROM source_freshness WHERE source = %s",
                    (source,),
                )
                row = cursor.fetchone()
        if row is None:
            return None
        return str(row["last_updated_at"])

    def get_listing(self, listing_id: str) -> dict | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT data_json FROM listings WHERE listing_id = %s",
                    (listing_id,),
                )
                row = cursor.fetchone()
        if row is None:
            return None
        return dict(row["data_json"])

    def get_listings_by_ids(self, listing_ids: list[str]) -> list[dict]:
        if not listing_ids:
            return []
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT data_json FROM listings WHERE listing_id = ANY(%s)",
                    (listing_ids,),
                )
                rows = cursor.fetchall()
        return [dict(row["data_json"]) for row in rows]

    def search_listings(self, query: str) -> list[dict]:
        pattern = f"%{query.lower()}%"
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT data_json FROM listings
                    WHERE lower(title) LIKE %s
                    """,
                    (pattern,),
                )
                rows = cursor.fetchall()
        return [dict(row["data_json"]) for row in rows]

    def find_listing_by_title(self, title: str) -> dict | None:
        lookup = title.strip().lower()
        if not lookup:
            return None
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT data_json FROM listings
                    WHERE lower(title) = %s
                    LIMIT 1
                    """,
                    (lookup,),
                )
                row = cursor.fetchone()
        if row is None:
            return None
        return dict(row["data_json"])


def create_listing_repository_from_env() -> tuple[Any, dict[str, str]]:
    backend = os.getenv("PARSER_DB_BACKEND", "postgres").strip().lower()
    if backend not in {"postgres", "postgresql"}:
        raise RuntimeError("Postgres-only mode: set PARSER_DB_BACKEND=postgres")

    dsn = os.getenv("PARSER_POSTGRES_DSN") or os.getenv("DATABASE_URL")
    if not dsn:
        raise RuntimeError("PARSER_POSTGRES_DSN (or DATABASE_URL) is required")

    repository = PostgreSQLListingRepository(dsn)
    return repository, {"backend": "postgres", "dsn": dsn}
