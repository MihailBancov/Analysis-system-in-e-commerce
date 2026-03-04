import unittest

from app.catalog_api import compare_products, get_product_detail, search_products
from app.repository import InMemoryListingRepository


class ApiRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repository = InMemoryListingRepository()
        self.repository.upsert_listing(
            listing_id="d-1",
            listing_data={"listingId": "d-1", "title": "Phone X", "source": "darwin"},
            last_updated_at="2026-02-20T12:00:00Z",
        )
        self.repository.upsert_listing(
            listing_id="e-2",
            listing_data={"listingId": "e-2", "title": "Phone Y", "source": "enter"},
            last_updated_at="2026-02-20T12:00:00Z",
        )

    def test_search_response_uses_success_envelope(self) -> None:
        response = search_products(self.repository, "phone")

        self.assertIn("data", response)
        self.assertIn("error", response)
        self.assertIsNone(response["error"])
        self.assertEqual(response["data"]["count"], 2)

    def test_detail_response_uses_success_envelope(self) -> None:
        response = get_product_detail(self.repository, "d-1")

        self.assertIn("data", response)
        self.assertIn("error", response)
        self.assertIsNone(response["error"])
        self.assertEqual(response["data"]["listingId"], "d-1")

    def test_compare_response_uses_success_envelope(self) -> None:
        response = compare_products(self.repository, ["d-1", "e-2"])

        self.assertIn("data", response)
        self.assertIn("error", response)
        self.assertIsNone(response["error"])
        self.assertEqual(response["data"]["count"], 2)

    def test_detail_missing_uses_problem_details(self) -> None:
        response = get_product_detail(self.repository, "missing")

        self.assertEqual(response["status"], 404)
        self.assertEqual(response["title"], "Not Found")
        self.assertIn("/api/v1/products/missing", response["instance"])


if __name__ == "__main__":
    unittest.main()
