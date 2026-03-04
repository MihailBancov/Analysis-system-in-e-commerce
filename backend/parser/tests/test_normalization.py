import unittest

from app.normalization import (
    normalize_bomba,
    normalize_darwin,
    normalize_enter,
    normalize_listing,
    normalize_listing_with_reason,
)


class NormalizationTests(unittest.TestCase):
    def test_normalize_darwin_maps_fields(self) -> None:
        raw = {
            "listingId": "d-1",
            "name": "Phone X",
            "brand": "BrandA",
            "category": "Phones",
            "price": 1000,
            "currency": "MDL",
            "availability": "available",
            "productId": "p-1",
            "url": "https://darwin.example/item",
        }
        normalized = normalize_darwin(raw, "2026-02-20T12:00:00Z")

        self.assertIsNotNone(normalized)
        self.assertEqual(normalized.listing_id, "d-1")
        self.assertEqual(normalized.title, "Phone X")
        self.assertEqual(normalized.currency, "MDL")
        self.assertEqual(normalized.availability, "in_stock")
        self.assertIn("raw", normalized.source_metadata)

    def test_normalize_enter_maps_fields(self) -> None:
        raw = {
            "id": "e-1",
            "title": "Phone Y",
            "maker": "BrandB",
            "group": "Phones",
            "price_amount": "1299",
            "price_currency": "EUR",
            "in_stock": True,
            "product_url": "https://enter.example/item",
        }
        normalized = normalize_enter(raw, "2026-02-20T12:00:00Z")

        self.assertIsNotNone(normalized)
        self.assertEqual(normalized.listing_id, "e-1")
        self.assertEqual(normalized.currency, "EUR")
        self.assertEqual(normalized.availability, "in_stock")

    def test_normalize_bomba_maps_fields(self) -> None:
        raw = {
            "sku": "b-1",
            "productName": "Phone Z",
            "brandName": "BrandC",
            "categoryName": "Phones",
            "currentPrice": 900,
            "currency": "USD",
            "available": False,
            "productUrl": "https://bomba.example/item",
        }
        normalized = normalize_bomba(raw, "2026-02-20T12:00:00Z")

        self.assertIsNotNone(normalized)
        self.assertEqual(normalized.listing_id, "b-1")
        self.assertEqual(normalized.currency, "USD")
        self.assertEqual(normalized.availability, "out_of_stock")

    def test_normalize_listing_rejects_invalid_currency(self) -> None:
        raw = {"listingId": "d-2", "name": "Phone", "price": 100, "currency": "GBP"}
        normalized = normalize_listing("darwin", raw, "2026-02-20T12:00:00Z")

        self.assertIsNone(normalized)

    def test_normalize_listing_reason_for_missing_title(self) -> None:
        raw = {"listingId": "d-4", "price": 100, "currency": "MDL"}
        normalized, reason = normalize_listing_with_reason("darwin", raw, "2026-02-20T12:00:00Z")

        self.assertIsNone(normalized)
        self.assertEqual(reason, "missing_title")

    def test_normalize_listing_rejects_missing_price(self) -> None:
        raw = {"listingId": "d-3", "name": "Phone", "currency": "MDL"}
        normalized = normalize_listing("darwin", raw, "2026-02-20T12:00:00Z")

        self.assertIsNone(normalized)


if __name__ == "__main__":
    unittest.main()
