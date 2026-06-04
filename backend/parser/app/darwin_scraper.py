from __future__ import annotations

import hashlib
import html as html_lib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import as_completed
from urllib.parse import urljoin
import urllib.request
from urllib.parse import urlparse, urlsplit, urlunsplit, parse_qsl, urlencode
from typing import Any

try:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - optional dependency
    PlaywrightTimeoutError = Exception  # type: ignore[assignment]
    sync_playwright = None  # type: ignore[assignment]

DARWIN_CATEGORY_URLS: list[tuple[str, str]] = [
    ("Телефоны | Планшеты", "https://darwin.md/ru/telefoane"),
    ("Ноутбуки | ПК", "https://darwin.md/ru/noutbuki"),
    ("Гейминг", "https://darwin.md/ru/gaming"),
    ("Умные часы | Браслеты", "https://darwin.md/ru/gadgets/umnye-chasy-i-fitnes-braslety"),
    ("Фото | Видео | Влоги", "https://darwin.md/ru/foto-i-video"),
    ("Аудио | ТВ | Мультимедиа", "https://darwin.md/ru/akustika"),
    ("Бытовая техника", "https://darwin.md/ru/bytovaya-tehnika"),
]

PLAYWRIGHT_MAX_CATEGORY_WORKERS = 4
PLAYWRIGHT_RESOURCE_TYPES_TO_BLOCK = {"image", "stylesheet", "font", "media"}


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _availability_to_flag(value: Any) -> str:
    if not isinstance(value, str):
        return "unknown"
    lowered = value.lower()
    if "instock" in lowered or "in_stock" in lowered:
        return "in_stock"
    if "outofstock" in lowered or "out_of_stock" in lowered:
        return "out_of_stock"
    return "unknown"


def _dedupe_products(products: list[dict]) -> list[dict]:
    seen: set[str] = set()
    unique: list[dict] = []
    for product in products:
        key = str(product.get("listingId") or product.get("url") or product.get("name"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(product)
    return unique


def _same_path(url_a: str, url_b: str) -> bool:
    parsed_a = urlparse(url_a)
    parsed_b = urlparse(url_b)
    return parsed_a.path.rstrip("/") == parsed_b.path.rstrip("/")


def _extract_pagination_urls(html: str, category_url: str) -> list[str]:
    page_urls: set[str] = set()
    for href in re.findall(r'href=["\']([^"\']+)["\']', html, flags=re.IGNORECASE):
        resolved = urljoin(category_url, href)
        if not _same_path(resolved, category_url):
            continue
        if "page=" in resolved:
            page_urls.add(resolved)
    return sorted(page_urls)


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


def _normalize_product(
    *,
    name: object,
    brand: object,
    price: object,
    currency: object,
    url: object,
    product_id: object,
    availability: object,
    base_url: str,
    category: str | None = None,
    image_url: object | None = None,
) -> dict | None:
    name_text = str(name).strip() if name is not None else ""
    price_value = _as_float(price)
    if not name_text or price_value is None:
        return None

    resolved_url = str(url).strip() if url is not None else base_url
    if not resolved_url.startswith("http"):
        resolved_url = urljoin(base_url, resolved_url)

    normalized_image_url = str(image_url).strip() if image_url is not None else ""
    if normalized_image_url and not normalized_image_url.startswith("http"):
        normalized_image_url = urljoin(base_url, normalized_image_url)

    listing_id_source = str(product_id or resolved_url or name_text)
    listing_id = hashlib.sha1(listing_id_source.encode("utf-8")).hexdigest()[:16]
    return {
        "listingId": listing_id,
        "name": name_text,
        "brand": str(brand).strip() if brand is not None and str(brand).strip() else None,
        "source": "darwin",
        "price": price_value,
        "currency": str(currency or "MDL"),
        "availability": _availability_to_flag(availability),
        "productId": str(product_id) if product_id else None,
        "url": resolved_url,
        "category": category,
        "imageUrl": normalized_image_url or None,
    }


def _extract_image_url_from_context(context_html: str, base_url: str) -> str | None:
    img_tags = re.findall(r"<img\b[^>]*>", context_html, flags=re.IGNORECASE)
    if not img_tags:
        return None

    for tag in img_tags:
        for pattern in (
            r'data-src=["\'](?P<value>[^"\']+)["\']',
            r'src=["\'](?P<value>[^"\']+)["\']',
            r'data-original=["\'](?P<value>[^"\']+)["\']',
            r'data-srcset=["\'](?P<value>[^"\']+)["\']',
            r'srcset=["\'](?P<value>[^"\']+)["\']',
        ):
            match = re.search(pattern, tag, flags=re.IGNORECASE)
            if match is None:
                continue

            raw_value = match.group("value").strip()
            if not raw_value:
                continue

            if "srcset" in pattern:
                first_candidate = raw_value.split(",", maxsplit=1)[0].strip().split(" ", maxsplit=1)[0].strip()
                raw_value = first_candidate

            if not raw_value:
                continue
            if raw_value.startswith("http"):
                return raw_value
            return urljoin(base_url, raw_value)

    return None


def parse_darwin_html_fallback(html: str, base_url: str, category: str | None = None) -> list[dict]:
    products: list[dict] = []

    # Strategy 1: Darwin category pages expose product data in GA4 blobs.
    link_tag_pattern = re.compile(r"<a[^>]*>", flags=re.IGNORECASE)
    for tag_match in link_tag_pattern.finditer(html):
        tag = tag_match.group(0)
        if "product-link" not in tag:
            continue

        ga4_match = re.search(r'data-ga4=["\'](?P<ga4>.*?)["\']', tag, flags=re.IGNORECASE)
        if ga4_match is None:
            continue

        href_match = re.search(r'href=["\'](?P<href>[^"\']+)["\']', tag, flags=re.IGNORECASE)
        context_start = max(0, tag_match.start() - 1600)
        context_end = min(len(html), tag_match.start() + 1600)
        image_url = _extract_image_url_from_context(html[context_start:context_end], base_url)
        raw_payload = html_lib.unescape(ga4_match.group("ga4"))

        try:
            payload = json.loads(raw_payload)
        except json.JSONDecodeError:
            continue

        ecommerce = payload.get("ecommerce") if isinstance(payload, dict) else None
        items = ecommerce.get("items") if isinstance(ecommerce, dict) else None
        if not isinstance(items, list):
            continue

        for item in items:
            if not isinstance(item, dict):
                continue
            normalized = _normalize_product(
                name=item.get("item_name"),
                brand=item.get("item_brand"),
                price=item.get("price"),
                currency=ecommerce.get("currency") if isinstance(ecommerce, dict) else "MDL",
                url=(href_match.group("href") if href_match else base_url),
                product_id=item.get("item_id"),
                availability="https://schema.org/InStock",
                base_url=base_url,
                category=category,
                image_url=image_url,
            )
            if normalized is not None:
                products.append(normalized)

    # Strategy 2: capture inline JSON fragments with minimal product fields.
    fragment_pattern = re.compile(
        r'\{[^{}]{0,500}"name"\s*:\s*"(?P<name>[^"\\]{1,200})"[^{}]{0,500}?"price"\s*:\s*"?(?P<price>[0-9]+(?:\.[0-9]+)?)"?[^{}]{0,500}\}',
        flags=re.IGNORECASE,
    )
    for match in fragment_pattern.finditer(html):
        fragment = match.group(0)
        url_match = re.search(r'"url"\s*:\s*"(?P<url>[^"\\]+)"', fragment)
        currency_match = re.search(r'"priceCurrency"\s*:\s*"(?P<currency>[A-Z]{3})"', fragment)
        availability_match = re.search(r'"availability"\s*:\s*"(?P<availability>[^"\\]+)"', fragment)
        product_id_match = re.search(r'"(?:sku|productID|productId)"\s*:\s*"(?P<id>[^"\\]+)"', fragment)
        brand_match = re.search(r'"brand"\s*:\s*"(?P<brand>[^"\\]+)"', fragment)
        if brand_match is None:
            brand_match = re.search(r'"brand"\s*:\s*\{[^{}]{0,120}"name"\s*:\s*"(?P<brand>[^"\\]+)"', fragment)
        image_match = re.search(r'"(?:image|imageUrl|thumbnailUrl)"\s*:\s*"(?P<image>[^"\\]+)"', fragment)

        normalized = _normalize_product(
            name=html_lib.unescape(match.group("name")),
            brand=(brand_match.group("brand") if brand_match else None),
            price=match.group("price"),
            currency=(currency_match.group("currency") if currency_match else "MDL"),
            url=(url_match.group("url") if url_match else base_url),
            product_id=(product_id_match.group("id") if product_id_match else None),
            availability=(availability_match.group("availability") if availability_match else None),
            base_url=base_url,
            category=category,
            image_url=(image_match.group("image") if image_match else None),
        )
        if normalized is not None:
            products.append(normalized)

    # Strategy 3: anchor + nearby price snippets.
    card_pattern = re.compile(
        r'<a[^>]*href=["\'](?P<href>[^"\']+)["\'][^>]*>\s*(?P<title>[^<]{3,200})\s*</a>',
        flags=re.IGNORECASE,
    )
    for match in card_pattern.finditer(html):
        href = match.group("href")
        if "/product/" not in href:
            continue
        tail = html[match.end() : match.end() + 500]
        price_match = re.search(r'(?P<price>[0-9]{2,7}(?:\.[0-9]{1,2})?)\s*(?:MDL|лей|lei|EUR|USD)', tail, flags=re.IGNORECASE)
        if price_match is None:
            continue
        currency_match = re.search(r'(MDL|EUR|USD)', tail, flags=re.IGNORECASE)
        context_start = max(0, match.start() - 500)
        context_end = min(len(html), match.end() + 800)
        image_url = _extract_image_url_from_context(html[context_start:context_end], base_url)
        normalized = _normalize_product(
            name=html_lib.unescape(match.group("title")),
            brand=None,
            price=price_match.group("price"),
            currency=(currency_match.group(1).upper() if currency_match else "MDL"),
            url=href,
            product_id=None,
            availability=None,
            base_url=base_url,
            category=category,
            image_url=image_url,
        )
        if normalized is not None:
            products.append(normalized)

    return _dedupe_products(products)


def _fetch_html(url: str, timeout_seconds: int) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "price-aggregator-bot/1.0 (+https://darwin.md/ru)",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        return response.read().decode("utf-8", errors="ignore")


def _parse_page(html: str, page_url: str, category: str | None) -> list[dict]:
    return parse_darwin_html_fallback(html, page_url, category=category)


def _crawl_category(
    *,
    category_name: str,
    category_url: str,
    timeout_seconds: int,
    max_pages_per_category: int | None,
) -> list[dict]:
    products: list[dict] = []
    visited: set[str] = set()
    queue: list[str] = [category_url]
    hard_page_limit = max_pages_per_category if max_pages_per_category is not None else 500

    while queue and len(visited) < hard_page_limit:
        page_url = queue.pop(0)
        if page_url in visited:
            continue
        visited.add(page_url)

        try:
            html = _fetch_html(page_url, timeout_seconds)
        except Exception:
            continue

        products.extend(_parse_page(html, page_url, category_name))

        for pagination_url in _extract_pagination_urls(html, category_url):
            if pagination_url not in visited and pagination_url not in queue:
                queue.append(pagination_url)

        # Some Darwin category pages do not render explicit pagination anchors in static HTML.
        # Advance to the next numeric page proactively and stop naturally when parsing yields no items.
        next_page = _with_page_query(page_url, _page_number_from_url(page_url) + 1)
        if next_page not in visited and next_page not in queue:
            queue.append(next_page)

    return products


def _crawl_categories_with_playwright(
    *,
    categories: list[tuple[str, str]],
    timeout_seconds: int,
    max_pages_per_category: int | None,
) -> list[dict]:
    if sync_playwright is None:
        raise RuntimeError("Playwright is not installed")

    hard_page_limit = max_pages_per_category if max_pages_per_category is not None else 500
    max_workers = min(len(categories), PLAYWRIGHT_MAX_CATEGORY_WORKERS)
    products: list[dict] = []

    def _crawl_single_category(category_name: str, category_url: str) -> list[dict]:
        category_products: list[dict] = []
        seen_listing_ids: set[str] = set()

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                args=[
                    "--disable-gpu",
                    "--disable-dev-shm-usage",
                    "--disable-background-networking",
                    "--disable-background-timer-throttling",
                ],
            )
            try:
                context = browser.new_context()
                context.route(
                    "**/*",
                    lambda route: route.abort()
                    if route.request.resource_type in PLAYWRIGHT_RESOURCE_TYPES_TO_BLOCK
                    else route.continue_(),
                )
                page = context.new_page()

                for page_number in range(1, hard_page_limit + 1):
                    page_url = _with_page_query(category_url, page_number)
                    try:
                        page.goto(page_url, wait_until="domcontentloaded", timeout=timeout_seconds * 1000)
                    except PlaywrightTimeoutError:
                        break
                    except Exception:
                        break

                    parsed = _parse_page(page.content(), page.url, category_name)
                    if not parsed:
                        break

                    new_items = 0
                    for item in parsed:
                        listing_id = str(item.get("listingId") or "")
                        if listing_id and listing_id in seen_listing_ids:
                            continue
                        if listing_id:
                            seen_listing_ids.add(listing_id)
                        category_products.append(item)
                        new_items += 1

                    # Stop once pagination no longer produces unseen listings.
                    if new_items == 0:
                        break
            finally:
                browser.close()

        return category_products

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_category = {
            executor.submit(_crawl_single_category, category_name, category_url): (category_name, category_url)
            for category_name, category_url in categories
        }
        for future in as_completed(future_to_category):
            category_name, category_url = future_to_category[future]
            try:
                products.extend(future.result())
            except Exception:
                # If one category fails in Playwright, keep crawling it via plain HTTP.
                products.extend(
                    _crawl_category(
                        category_name=category_name,
                        category_url=category_url,
                        timeout_seconds=timeout_seconds,
                        max_pages_per_category=hard_page_limit,
                    )
                )

    return products


def fetch_darwin_listings(
    base_url: str,
    timeout_seconds: int = 20,
    limit: int | None = None,
    crawl_categories: bool = True,
    max_pages_per_category: int | None = None,
    use_playwright: bool = True,
) -> list[dict]:
    products: list[dict] = []

    if crawl_categories:
        if use_playwright:
            try:
                products.extend(
                    _crawl_categories_with_playwright(
                        categories=DARWIN_CATEGORY_URLS,
                        timeout_seconds=timeout_seconds,
                        max_pages_per_category=max_pages_per_category,
                    )
                )
            except Exception:
                # Fall back to plain HTTP crawling if Playwright is unavailable.
                for category_name, category_url in DARWIN_CATEGORY_URLS:
                    products.extend(
                        _crawl_category(
                            category_name=category_name,
                            category_url=category_url,
                            timeout_seconds=timeout_seconds,
                            max_pages_per_category=max_pages_per_category,
                        )
                    )
        else:
            for category_name, category_url in DARWIN_CATEGORY_URLS:
                products.extend(
                    _crawl_category(
                        category_name=category_name,
                        category_url=category_url,
                        timeout_seconds=timeout_seconds,
                        max_pages_per_category=max_pages_per_category,
                    )
                )

    if not products:
        html = _fetch_html(base_url, timeout_seconds)
        products.extend(_parse_page(html, base_url, None))

    deduped = _dedupe_products(products)
    if limit is None:
        return deduped
    return deduped[:limit]
