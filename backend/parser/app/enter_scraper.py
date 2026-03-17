from __future__ import annotations

import html as html_lib
import json
import re
from urllib.parse import urljoin
import urllib.request


def _extract_attributes(tag: str) -> dict[str, str]:
    attributes: dict[str, str] = {}
    for match in re.finditer(r'(?P<name>[a-zA-Z0-9_:-]+)=["\'](?P<value>.*?)["\']', tag):
        attributes[match.group("name")] = html_lib.unescape(match.group("value"))
    return attributes


def _extract_item_from_gtm(gtm_payload: str) -> dict | None:
    try:
        parsed = json.loads(gtm_payload)
    except json.JSONDecodeError:
        return None

    ecommerce = parsed.get("ecommerce")
    if not isinstance(ecommerce, dict):
        return None
    items = ecommerce.get("items")
    if not isinstance(items, list) or not items:
        return None

    first_item = items[0]
    if not isinstance(first_item, dict):
        return None
    return first_item


def _extract_product_url_from_block(block_html: str, base_url: str) -> str | None:
    for anchor_match in re.finditer(r"<a\b[^>]*>", block_html, flags=re.IGNORECASE):
        attributes = _extract_attributes(anchor_match.group(0))
        class_name = (attributes.get("class") or "").strip()
        href = (attributes.get("href") or "").strip()
        if not href or "stretched-link" not in class_name:
            continue
        return urljoin(base_url, href)
    return None


def parse_enter_html(html: str, base_url: str) -> list[dict]:
    products: list[dict] = []
    seen_ids: set[str] = set()

    card_matches = list(
        re.finditer(
            r"<div\b[^>]*class=[\"\'][^\"\']*product-card[^\"\']*[\"\'][^>]*>",
            html,
            flags=re.IGNORECASE,
        )
    )

    for index, match in enumerate(card_matches):
        tag = match.group(0)
        attributes = _extract_attributes(tag)
        gtm_payload = (attributes.get("data-gtm") or "").strip()
        if not gtm_payload:
            continue

        item = _extract_item_from_gtm(gtm_payload)
        if item is None:
            continue

        next_start = card_matches[index + 1].start() if index + 1 < len(card_matches) else len(html)
        block_html = html[match.start():next_start]
        product_url = _extract_product_url_from_block(block_html, base_url)

        item_id = str(item.get("item_id") or "").strip()
        title = str(item.get("item_name") or "").strip()
        price = item.get("price")
        if not item_id or not title or price is None or not product_url:
            continue
        if item_id in seen_ids:
            continue
        seen_ids.add(item_id)

        products.append(
            {
                "sku": item_id,
                "title": title,
                "maker": str(item.get("item_brand") or "").strip() or None,
                "group": str(item.get("item_category") or "").strip() or None,
                "price_amount": price,
                "price_currency": str(item.get("currency") or "MDL").strip() or "MDL",
                "in_stock": True,
                "product_url": product_url,
            }
        )

    return products


def _fetch_html(url: str, timeout_seconds: int) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "price-aggregator-bot/1.0 (+https://enter.online)",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        return response.read().decode("utf-8", errors="ignore")


def fetch_enter_listings(
    base_url: str,
    timeout_seconds: int = 20,
    limit: int | None = None,
) -> list[dict]:
    html = _fetch_html(base_url, timeout_seconds)
    parsed = parse_enter_html(html, base_url)
    if limit is None:
        return parsed
    return parsed[:limit]