import unittest

from app.bomba_scraper import parse_bomba_html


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

    def test_parse_bomba_html_dedupes_by_product_id(self) -> None:
        html = """
        <a href="/ru/product/p1/" class="ecommerce-list-data" data-ecom_name="P1" data-ecom_price="100" data-ecom_id="1"></a>
        <a href="/ru/product/p1/" class="ecommerce-list-data" data-ecom_name="P1" data-ecom_price="100" data-ecom_id="1"></a>
        """

        items = parse_bomba_html(html, "https://bomba.md/ru/")

        self.assertEqual(len(items), 1)


if __name__ == "__main__":
    unittest.main()
