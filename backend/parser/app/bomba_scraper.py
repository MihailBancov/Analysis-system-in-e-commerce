from __future__ import annotations

import html as html_lib
import re
from urllib.parse import urljoin
import urllib.request


def _extract_attributes(tag: str) -> dict[str, str]:
    attributes: dict[str, str] = {}
    for match in re.finditer(r'(?P<name>[a-zA-Z0-9_:-]+)=["\'](?P<value>.*?)["\']', tag):
        attributes[match.group("name")] = html_lib.unescape(match.group("value"))
    return attributes


def parse_bomba_html(html: str, base_url: str) -> list[dict]:
    products: list[dict] = []
    seen_product_ids: set[str] = set()

    for tag_match in re.finditer(r"<a\b[^>]*>", html, flags=re.IGNORECASE):
        tag = tag_match.group(0)
        if "ecommerce-list-data" not in tag:
            continue

        attributes = _extract_attributes(tag)
        product_id = (attributes.get("data-ecom_id") or "").strip()
        name = (attributes.get("data-ecom_name") or "").strip()
        price = (attributes.get("data-ecom_price") or "").strip()
        category = (attributes.get("data-ecom_category") or "").strip() or None
        brand = (attributes.get("data-ecom_brand") or "").strip() or None
        href = (attributes.get("href") or "").strip()

        if not product_id or not name or not price or not href:
            continue
        if product_id in seen_product_ids:
            continue
        seen_product_ids.add(product_id)

        products.append(
            {
                "productId": product_id,
                "productName": name,
                "brandName": brand,
                "categoryName": category,
                "currentPrice": price,
                "currency": "MDL",
                "available": True,
                "productUrl": urljoin(base_url, href),
            }
        )

    return products


def _fetch_html(url: str, timeout_seconds: int) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "price-aggregator-bot/1.0 (+https://bomba.md)",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        return response.read().decode("utf-8", errors="ignore")


def fetch_bomba_listings(
    base_url: str,
    timeout_seconds: int = 20,
    limit: int | None = None,
) -> list[dict]:
    html = _fetch_html(base_url, timeout_seconds)
    parsed = parse_bomba_html(html, base_url)
    if limit is None:
        return parsed
    return parsed[:limit]
