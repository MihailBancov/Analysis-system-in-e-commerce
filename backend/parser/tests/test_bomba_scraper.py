import unittest
from unittest.mock import patch

from app.bomba_scraper import parse_bomba_html
from app.bomba_scraper import fetch_bomba_listings


class BombaScraperTests(unittest.TestCase):
    def test_parse_bomba_html_extracts_ecommerce_items(self) -> None:
        html = """
        <a href="/ru/product/smartfon-xiaomi-redmi-15c-4-128gb-midnight-black-1147052/"
           class="ecommerce-list-data"
           data-ecom_name="Смартфон Xiaomi Redmi 15C 4/128GB Midnight Black"
           data-ecom_price="2199.00"
           data-ecom_id="1147052"
           data-ecom_category="Смартфоны"
           data-ecom_brand="Xiaomi">
        </a>
        <img data-src="https://bomba.md/upload/xiaomi-1147052.webp" alt="Xiaomi" />
        """

        items = parse_bomba_html(html, "https://bomba.md/ru/")

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["productId"], "1147052")
        self.assertEqual(items[0]["productName"], "Смартфон Xiaomi Redmi 15C 4/128GB Midnight Black")
        self.assertEqual(items[0]["currentPrice"], "2199.00")
        self.assertEqual(
            items[0]["productUrl"],
            "https://bomba.md/ru/product/smartfon-xiaomi-redmi-15c-4-128gb-midnight-black-1147052/",
        )
        self.assertEqual(items[0]["imageUrl"], "https://bomba.md/upload/xiaomi-1147052.webp")

    def test_parse_bomba_html_dedupes_by_product_id(self) -> None:
        html = """
        <a href="/ru/product/p1/" class="ecommerce-list-data" data-ecom_name="P1" data-ecom_price="100" data-ecom_id="1"></a>
        <a href="/ru/product/p1/" class="ecommerce-list-data" data-ecom_name="P1" data-ecom_price="100" data-ecom_id="1"></a>
        """

        items = parse_bomba_html(html, "https://bomba.md/ru/")

        self.assertEqual(len(items), 1)

    def test_parse_bomba_html_ignores_brand_logo_and_uses_product_image(self) -> None:
        html = """
        <img src="https://bomba.md/public/brand/1523.webp" alt="Apple Authorized Reseller" />
        <a href="/ru/product/apple-iphone-16-128gb-1071678/"
           class="ecommerce-list-data"
           data-ecom_name="Смартфон Apple iPhone 16 8/128GB Ultramarine"
           data-ecom_price="21999.00"
           data-ecom_id="1071678"
           data-ecom_category="Смартфоны"
           data-ecom_brand="Apple">
        </a>
        <img data-src="https://bomba.md/upload/iphone-16-ultramarine.webp" class="product-image" alt="Apple iPhone 16" />
        """

        items = parse_bomba_html(html, "https://bomba.md/ru/")

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["imageUrl"], "https://bomba.md/upload/iphone-16-ultramarine.webp")

    @patch("app.bomba_scraper._fetch_html")
    def test_fetch_bomba_listings_crawls_pagination(self, fetch_mock) -> None:
        page_1 = """
        <a href="/ru/?page=2">2</a>
        <a href="/ru/product/p1/" class="ecommerce-list-data" data-ecom_name="P1" data-ecom_price="100" data-ecom_id="1"></a>
        """
        page_2 = """
        <a href="/ru/product/p2/" class="ecommerce-list-data" data-ecom_name="P2" data-ecom_price="200" data-ecom_id="2"></a>
        """

        def side_effect(url: str, timeout_seconds: int) -> str:
            if "page=2" in url:
                return page_2
            return page_1

        fetch_mock.side_effect = side_effect

        items = fetch_bomba_listings(
            "https://bomba.md/ru/",
            timeout_seconds=5,
            max_pages=2,
        )

        self.assertEqual(len(items), 2)
        self.assertEqual({item["productId"] for item in items}, {"1", "2"})


if __name__ == "__main__":
    unittest.main()
