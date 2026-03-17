from __future__ import annotations

import argparse
import json
import os
from typing import Any

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - optional dependency
    psycopg = None  # type: ignore[assignment]
    dict_row = None  # type: ignore[assignment]


def _connect_postgres(dsn: str):
    if psycopg is None:
        raise RuntimeError("PostgreSQL support requires psycopg. Install: pip install psycopg[binary]")
    assert dict_row is not None
    return psycopg.connect(dsn, row_factory=dict_row)


def _fetch_rows(connection: Any, query: str, params: tuple[Any, ...]) -> list[dict]:
    with connection.cursor() as cursor:
        pg_query = query.replace("?", "%s")
        cursor.execute(pg_query, params)
        rows = cursor.fetchall()
    return [dict(row) for row in rows]


def _print_titles(connection: Any, source: str, limit: int, show_price: bool) -> None:
    rows = _fetch_rows(
        connection,
        """
        SELECT title, last_updated_at, data_json
        FROM listings
        WHERE source = ?
        ORDER BY last_updated_at DESC
        LIMIT ?
        """,
        (source, limit),
    )

    if not rows:
        print(f"No listings found for source '{source}'.")
        return

    for row in rows:
        if show_price:
            raw_payload = row["data_json"]
            payload = raw_payload if isinstance(raw_payload, dict) else json.loads(raw_payload)
            price = payload.get("price")
            currency = payload.get("currency") or ""
            print(f"{row['last_updated_at']} | {row['title']} | {price} {currency}".rstrip())
            continue
        print(f"{row['last_updated_at']} | {row['title']}")



def _print_json(connection: Any, source: str, limit: int) -> None:
    rows = _fetch_rows(
        connection,
        """
        SELECT data_json
        FROM listings
        WHERE source = ?
        ORDER BY last_updated_at DESC
        LIMIT ?
        """,
        (source, limit),
    )

    if not rows:
        print(f"No listings found for source '{source}'.")
        return

    for row in rows:
        raw_payload = row["data_json"]
        parsed = raw_payload if isinstance(raw_payload, dict) else json.loads(raw_payload)
        print(json.dumps(parsed, ensure_ascii=False, indent=2))



def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="View listings from parser PostgreSQL database.")
    parser.add_argument("source", help="Marketplace source (e.g. darwin, enter, bomba)")
    parser.add_argument("--json", action="store_true", help="Print full JSON payload for each listing")
    parser.add_argument("--show-price", action="store_true", help="Show price and currency in list output")
    parser.add_argument("--limit", type=int, default=30, help="Number of rows to print (default: 30)")
    parser.add_argument(
        "--dsn",
        default=os.getenv("PARSER_POSTGRES_DSN") or os.getenv("DATABASE_URL"),
        help="PostgreSQL DSN (default from PARSER_POSTGRES_DSN or DATABASE_URL)",
    )
    return parser



def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.limit <= 0:
        print("--limit must be greater than 0")
        return 1

    if not args.dsn:
        print("--dsn is required (or set PARSER_POSTGRES_DSN / DATABASE_URL)")
        return 1

    try:
        with _connect_postgres(args.dsn) as connection:
            if args.json:
                _print_json(connection, args.source, args.limit)
            else:
                _print_titles(connection, args.source, args.limit, args.show_price)
    except Exception as exc:
        print(f"Database error: {exc}")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
