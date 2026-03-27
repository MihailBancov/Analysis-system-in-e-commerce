from __future__ import annotations

from dataclasses import dataclass

SUPPORTED_CURRENCIES = {"MDL", "EUR", "USD", "RON"}


@dataclass(frozen=True)
class NormalizedProduct:
    listing_id: str
    source: str
    title: str
    brand: str | None
    category: str | None
    price: float
    currency: str
    availability: str
    last_updated_at: str
    source_product_id: str | None = None
    source_url: str | None = None
    image_url: str | None = None
    source_metadata: dict | None = None

    def to_dict(self) -> dict:
        return {
            "listingId": self.listing_id,
            "source": self.source,
            "title": self.title,
            "brand": self.brand,
            "category": self.category,
            "price": self.price,
            "currency": self.currency,
            "availability": self.availability,
            "lastUpdatedAt": self.last_updated_at,
            "sourceProductId": self.source_product_id,
            "sourceUrl": self.source_url,
            "imageUrl": self.image_url,
            "sourceMetadata": self.source_metadata,
        }


def _clean_optional(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    return str(value)


def _parse_price(value: object) -> float | None:
    if value is None:
        return None
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    if price < 0:
        return None
    return price


def _normalize_availability(value: object) -> str:
    if isinstance(value, bool):
        return "in_stock" if value else "out_of_stock"
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"in_stock", "in stock", "available", "yes", "true"}:
            return "in_stock"
        if lowered in {"out_of_stock", "out of stock", "unavailable", "no", "false"}:
            return "out_of_stock"
    return "unknown"


def _extract_listing_id(raw: dict) -> str | None:
    for key in ("listingId", "id", "productId", "sku"):
        value = raw.get(key)
        if value:
            return str(value)
    return None


def _build_source_metadata(raw: dict) -> dict:
    return {"raw": raw}


def _normalize_common(
    *,
    source: str,
    raw: dict,
    last_updated_at: str,
    title: object,
    brand: object,
    category: object,
    price: object,
    currency: object,
    availability: object,
    source_product_id: object | None = None,
    source_url: object | None = None,
    image_url: object | None = None,
) -> NormalizedProduct | None:
    product, _ = _normalize_common_with_reason(
        source=source,
        raw=raw,
        last_updated_at=last_updated_at,
        title=title,
        brand=brand,
        category=category,
        price=price,
        currency=currency,
        availability=availability,
        source_product_id=source_product_id,
        source_url=source_url,
        image_url=image_url,
    )
    return product


def _normalize_common_with_reason(
    *,
    source: str,
    raw: dict,
    last_updated_at: str,
    title: object,
    brand: object,
    category: object,
    price: object,
    currency: object,
    availability: object,
    source_product_id: object | None = None,
    source_url: object | None = None,
    image_url: object | None = None,
) -> tuple[NormalizedProduct | None, str | None]:
    listing_id = _extract_listing_id(raw)
    if not listing_id:
        return None, "missing_listing_id"

    title_value = _clean_optional(title)
    if not title_value:
        return None, "missing_title"

    price_value = _parse_price(price)
    if price_value is None:
        return None, "invalid_price"

    currency_value = _clean_optional(currency) or "MDL"
    currency_value = currency_value.upper()
    if currency_value not in SUPPORTED_CURRENCIES:
        return None, "unsupported_currency"

    return (
        NormalizedProduct(
        listing_id=listing_id,
        source=source,
        title=title_value,
        brand=_clean_optional(brand),
        category=_clean_optional(category),
        price=price_value,
        currency=currency_value,
        availability=_normalize_availability(availability),
        last_updated_at=last_updated_at,
        source_product_id=_clean_optional(source_product_id),
        source_url=_clean_optional(source_url),
        image_url=_clean_optional(image_url),
            source_metadata=_build_source_metadata(raw),
        ),
        None,
    )


def normalize_darwin(raw: dict, last_updated_at: str) -> NormalizedProduct | None:
    return _normalize_common(
        source="darwin",
        raw=raw,
        last_updated_at=last_updated_at,
        title=raw.get("name") or raw.get("title"),
        brand=raw.get("brand"),
        category=raw.get("category"),
        price=raw.get("price"),
        currency=raw.get("currency"),
        availability=raw.get("availability"),
        source_product_id=raw.get("productId"),
        source_url=raw.get("url"),
        image_url=raw.get("imageUrl") or raw.get("image_url") or raw.get("image"),
    )


def normalize_enter(raw: dict, last_updated_at: str) -> NormalizedProduct | None:
    return _normalize_common(
        source="enter",
        raw=raw,
        last_updated_at=last_updated_at,
        title=raw.get("title") or raw.get("name"),
        brand=raw.get("maker") or raw.get("brand"),
        category=raw.get("group") or raw.get("category"),
        price=raw.get("price_amount") or raw.get("price"),
        currency=raw.get("price_currency") or raw.get("currency"),
        availability=raw.get("in_stock") if "in_stock" in raw else raw.get("availability"),
        source_product_id=raw.get("sku") or raw.get("product_id"),
        source_url=raw.get("product_url") or raw.get("url"),
        image_url=raw.get("image_url") or raw.get("imageUrl") or raw.get("image"),
    )


def normalize_bomba(raw: dict, last_updated_at: str) -> NormalizedProduct | None:
    return _normalize_common(
        source="bomba",
        raw=raw,
        last_updated_at=last_updated_at,
        title=raw.get("productName") or raw.get("name") or raw.get("title"),
        brand=raw.get("brandName") or raw.get("brand"),
        category=raw.get("categoryName") or raw.get("category"),
        price=raw.get("price") or raw.get("currentPrice"),
        currency=raw.get("currency"),
        availability=raw.get("available") if "available" in raw else raw.get("availability"),
        source_product_id=raw.get("productId") or raw.get("sku"),
        source_url=raw.get("productUrl") or raw.get("url"),
        image_url=raw.get("imageUrl") or raw.get("image_url") or raw.get("image"),
    )


def normalize_listing(source: str, raw: dict, last_updated_at: str) -> NormalizedProduct | None:
    if source == "darwin":
        return normalize_darwin(raw, last_updated_at)
    if source == "enter":
        return normalize_enter(raw, last_updated_at)
    if source == "bomba":
        return normalize_bomba(raw, last_updated_at)
    return None


def normalize_listing_with_reason(
    source: str,
    raw: dict,
    last_updated_at: str,
) -> tuple[NormalizedProduct | None, str | None]:
    if source == "darwin":
        return _normalize_common_with_reason(
            source=source,
            raw=raw,
            last_updated_at=last_updated_at,
            title=raw.get("name") or raw.get("title"),
            brand=raw.get("brand"),
            category=raw.get("category"),
            price=raw.get("price"),
            currency=raw.get("currency"),
            availability=raw.get("availability"),
            source_product_id=raw.get("productId"),
            source_url=raw.get("url"),
            image_url=raw.get("imageUrl") or raw.get("image_url") or raw.get("image"),
        )
    if source == "enter":
        return _normalize_common_with_reason(
            source=source,
            raw=raw,
            last_updated_at=last_updated_at,
            title=raw.get("title") or raw.get("name"),
            brand=raw.get("maker") or raw.get("brand"),
            category=raw.get("group") or raw.get("category"),
            price=raw.get("price_amount") or raw.get("price"),
            currency=raw.get("price_currency") or raw.get("currency"),
            availability=raw.get("in_stock") if "in_stock" in raw else raw.get("availability"),
            source_product_id=raw.get("sku") or raw.get("product_id"),
            source_url=raw.get("product_url") or raw.get("url"),
            image_url=raw.get("image_url") or raw.get("imageUrl") or raw.get("image"),
        )
    if source == "bomba":
        return _normalize_common_with_reason(
            source=source,
            raw=raw,
            last_updated_at=last_updated_at,
            title=raw.get("productName") or raw.get("name") or raw.get("title"),
            brand=raw.get("brandName") or raw.get("brand"),
            category=raw.get("categoryName") or raw.get("category"),
            price=raw.get("price") or raw.get("currentPrice"),
            currency=raw.get("currency"),
            availability=raw.get("available") if "available" in raw else raw.get("availability"),
            source_product_id=raw.get("productId") or raw.get("sku"),
            source_url=raw.get("productUrl") or raw.get("url"),
            image_url=raw.get("imageUrl") or raw.get("image_url") or raw.get("image"),
        )
    return None, "unknown_source"
