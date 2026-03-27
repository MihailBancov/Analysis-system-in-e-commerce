from __future__ import annotations

import html as html_lib
import re
from urllib.parse import parse_qsl, urlencode
from urllib.parse import urljoin
from urllib.parse import urlparse, urlsplit, urlunsplit
import urllib.request

try:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - optional dependency
    PlaywrightTimeoutError = Exception  # type: ignore[assignment]
    sync_playwright = None  # type: ignore[assignment]


def _extract_attributes(tag: str) -> dict[str, str]:
    attributes: dict[str, str] = {}
    for match in re.finditer(r'(?P<name>[a-zA-Z0-9_:-]+)=["\'](?P<value>.*?)["\']', tag):
        attributes[match.group("name")] = html_lib.unescape(match.group("value"))
    return attributes


def _looks_like_logo_or_brand_image(url: str, attributes: dict[str, str]) -> bool:
    url_lower = url.lower()
    class_lower = (attributes.get("class") or "").lower()
    alt_lower = (attributes.get("alt") or "").lower()
    title_lower = (attributes.get("title") or "").lower()
    signals = " ".join([url_lower, class_lower, alt_lower, title_lower])

    if "/public/brand/" in url_lower:
        return True

    logo_markers = (
        "authorized reseller",
        "logo",
        "brand",
        "manufacturer",
    )
    if any(marker in signals for marker in logo_markers):
        has_product_hint = any(
            hint in signals
            for hint in ("product", "goods", "catalog", "item")
        )
        if not has_product_hint:
            return True

    return False


def _image_score(url: str, attributes: dict[str, str]) -> int:
    score = 0
    url_lower = url.lower()
    class_lower = (attributes.get("class") or "").lower()
    alt_lower = (attributes.get("alt") or "").lower()

    if any(token in class_lower for token in ("product", "item", "catalog", "card")):
        score += 3
    if any(token in alt_lower for token in ("product", "товар", "смартфон", "ноутбук", "планшет")):
        score += 2
    if any(token in url_lower for token in ("/upload/", "/storage/", "product", "goods")):
        score += 2
    if any(token in url_lower for token in ("brand", "logo")):
        score -= 3

    return score


def _extract_image_from_context(context_html: str, base_url: str) -> str | None:
    img_tags = re.findall(r"<img\b[^>]*>", context_html, flags=re.IGNORECASE)
    best_url: str | None = None
    best_score = -999

    for tag in img_tags:
        attributes = _extract_attributes(tag)
        raw_value = (
            (attributes.get("data-src") or "").strip()
            or (attributes.get("src") or "").strip()
            or (attributes.get("data-original") or "").strip()
            or (attributes.get("data-srcset") or "").strip()
            or (attributes.get("srcset") or "").strip()
        )
        if not raw_value:
            continue

        if "," in raw_value:
            raw_value = raw_value.split(",", maxsplit=1)[0].strip()
        if " " in raw_value:
            raw_value = raw_value.split(" ", maxsplit=1)[0].strip()
        if not raw_value:
            continue

        resolved = urljoin(base_url, raw_value)
        if _looks_like_logo_or_brand_image(resolved, attributes):
            continue

        score = _image_score(resolved, attributes)
        if score > best_score:
            best_score = score
            best_url = resolved

    return best_url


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

        context_start = max(0, tag_match.start() - 1800)
        context_end = min(len(html), tag_match.start() + 1800)
        image_url = _extract_image_from_context(html[context_start:context_end], base_url)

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
                "imageUrl": image_url,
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
    max_pages: int | None = None,
    use_playwright: bool = False,
) -> list[dict]:
    if use_playwright and sync_playwright is not None:
        hard_page_limit = max_pages if max_pages is not None else 500
        products: list[dict] = []
        seen_product_ids: set[str] = set()

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                args=[
                    "--disable-gpu",
                    "--disable-dev-shm-usage",
                    "--disable-background-networking",
                ],
            )
            try:
                context = browser.new_context()
                page = context.new_page()

                for page_number in range(1, hard_page_limit + 1):
                    page_url = _with_page_query(base_url, page_number)
                    try:
                        page.goto(page_url, wait_until="networkidle", timeout=timeout_seconds * 1000)
                    except PlaywrightTimeoutError:
                        break
                    except Exception:
                        break

                    parsed = parse_bomba_html(page.content(), page.url)
                    if not parsed:
                        if page_number == 1:
                            break
                        break

                    new_items = 0
                    for item in parsed:
                        product_id = str(item.get("productId") or "")
                        if product_id and product_id in seen_product_ids:
                            continue
                        if product_id:
                            seen_product_ids.add(product_id)
                        products.append(item)
                        new_items += 1

                    if new_items == 0:
                        break
            finally:
                browser.close()

        if limit is None:
            return products
        return products[:limit]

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

        products.extend(parse_bomba_html(html, page_url))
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
