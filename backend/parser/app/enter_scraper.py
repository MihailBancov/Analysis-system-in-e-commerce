from __future__ import annotations

import html as html_lib
import json
import re
from urllib.parse import parse_qsl, urlencode
from urllib.parse import urljoin
from urllib.parse import urlparse, urlsplit, urlunsplit
import urllib.request


def _extract_attributes(tag: str) -> dict[str, str]:
    attributes: dict[str, str] = {}
    for match in re.finditer(r'(?P<name>[a-zA-Z0-9_:-]+)=["\'](?P<value>.*?)["\']', tag):
        attributes[match.group("name")] = html_lib.unescape(match.group("value"))
    return attributes


def _extract_items_from_gtm(gtm_payload: str) -> list[dict]:
    try:
        parsed = json.loads(gtm_payload)
    except json.JSONDecodeError:
        return []

    ecommerce = parsed.get("ecommerce")
    if not isinstance(ecommerce, dict):
        return []
    items = ecommerce.get("items")
    if not isinstance(items, list) or not items:
        return []

    parsed_items: list[dict] = []
    for item in items:
        if isinstance(item, dict):
            parsed_items.append(item)
    return parsed_items


def _extract_product_urls_from_block(block_html: str, base_url: str) -> list[str]:
    preferred: list[str] = []
    fallback: list[str] = []

    for anchor_match in re.finditer(r"<a\b[^>]*>", block_html, flags=re.IGNORECASE):
        attributes = _extract_attributes(anchor_match.group(0))
        class_name = (attributes.get("class") or "").strip().lower()
        href = (attributes.get("href") or "").strip()
        if not href:
            continue

        resolved = urljoin(base_url, href)
        if any(token in class_name for token in ("stretched-link", "product-link", "product-title")):
            if resolved not in preferred:
                preferred.append(resolved)
            continue
        if resolved not in fallback:
            fallback.append(resolved)

    return preferred + fallback


def _extract_image_url_from_block(block_html: str, base_url: str) -> str | None:
    img_match = re.search(r"<img\b[^>]*>", block_html, flags=re.IGNORECASE)
    if img_match is None:
        return None

    attributes = _extract_attributes(img_match.group(0))
    image_value = (
        attributes.get("src")
        or attributes.get("data-src")
        or attributes.get("data-original")
        or ""
    ).strip()
    if not image_value:
        return None
    return urljoin(base_url, image_value)


def _same_path(url_a: str, url_b: str) -> bool:
    parsed_a = urlparse(url_a)
    parsed_b = urlparse(url_b)
    return parsed_a.path.rstrip("/") == parsed_b.path.rstrip("/")


def _with_page_query(url: str, page_number: int) -> str:
    if page_number <= 1:
        return url
    parts = urlsplit(url)
    query_params = dict(parse_qsl(parts.query, keep_blank_values=True))
    query_params["page"] = str(page_number)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query_params), parts.fragment))


def _page_number_from_url(url: str) -> int:
    parts = urlsplit(url)
    query_params = dict(parse_qsl(parts.query, keep_blank_values=True))
    try:
        return int(query_params.get("page", "1"))
    except ValueError:
        return 1


def _extract_pagination_urls(html: str, category_url: str) -> list[str]:
    page_urls: set[str] = set()
    for href in re.findall(r'href=["\']([^"\']+)["\']', html, flags=re.IGNORECASE):
        resolved = urljoin(category_url, href)
        if not _same_path(resolved, category_url):
            continue
        if "page=" in resolved:
            page_urls.add(resolved)
    return sorted(page_urls)


def parse_enter_html(html: str, base_url: str) -> list[dict]:
    products: list[dict] = []
    seen_ids: set[str] = set()

    card_matches = list(
        re.finditer(
            r"<div\b[^>]*class=[\"\'][^\"\']*(?:product-card|product-item)[^\"\']*[\"\'][^>]*>",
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

        items = _extract_items_from_gtm(gtm_payload)
        if not items:
            continue

        next_start = card_matches[index + 1].start() if index + 1 < len(card_matches) else len(html)
        block_html = html[match.start():next_start]
        product_urls = _extract_product_urls_from_block(block_html, base_url)
        image_url = _extract_image_url_from_block(block_html, base_url)

        for item_index, item in enumerate(items):
            item_id = str(item.get("item_id") or "").strip()
            title = str(item.get("item_name") or "").strip()
            price = item.get("price")
            product_url = product_urls[item_index] if item_index < len(product_urls) else (product_urls[0] if product_urls else None)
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
                    "image_url": image_url,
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
    max_pages: int | None = None,
) -> list[dict]:
    products: list[dict] = []
    visited: set[str] = set()
    queue: list[str] = [base_url]
    hard_page_limit = max_pages if max_pages is not None else 500

    while queue and len(visited) < hard_page_limit:
        page_url = queue.pop(0)
        if page_url in visited:
            continue
        visited.add(page_url)

        try:
            html = _fetch_html(page_url, timeout_seconds)
        except Exception:
            continue

        products.extend(parse_enter_html(html, page_url))
        for pagination_url in _extract_pagination_urls(html, page_url):
            if pagination_url not in visited and pagination_url not in queue:
                queue.append(pagination_url)

        next_page = _with_page_query(page_url, _page_number_from_url(page_url) + 1)
        if next_page not in visited and next_page not in queue:
            queue.append(next_page)

    parsed = products
    if limit is None:
        return parsed
    return parsed[:limit]