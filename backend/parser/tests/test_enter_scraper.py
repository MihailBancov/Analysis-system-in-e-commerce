import unittest
from unittest.mock import patch

from app.enter_scraper import parse_enter_html
from app.enter_scraper import fetch_enter_listings


class EnterScraperTests(unittest.TestCase):
    def test_parse_enter_html_extracts_product_from_data_gtm_and_link(self) -> None:
        html = """
        <div class="product-item card product-card" data-gtm="{&quot;event&quot;:&quot;select_item&quot;,&quot;ecommerce&quot;:{&quot;currency&quot;:&quot;MDL&quot;,&quot;items&quot;:[{&quot;item_id&quot;:&quot;00-01180354-005&quot;,&quot;price&quot;:10499,&quot;item_name&quot;:&quot;Samsung Galaxy S24 FE&quot;,&quot;item_brand&quot;:&quot;Samsung&quot;,&quot;item_category&quot;:&quot;Смартфоны&quot;}]}}">
            <a href="https://enter.online/ru/telefony/smartfony/samsung-galaxy-s24-fe" class="stretched-link text-dark">
                <div class="product-title">Samsung Galaxy S24 FE</div>
            </a>
        </div>
        """

        items = parse_enter_html(html, "https://enter.online/ru/telefony/smartfony")

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["sku"], "00-01180354-005")
        self.assertEqual(items[0]["title"], "Samsung Galaxy S24 FE")
        self.assertEqual(items[0]["maker"], "Samsung")
        self.assertEqual(items[0]["group"], "Смартфоны")
        self.assertEqual(items[0]["price_amount"], 10499)
        self.assertEqual(items[0]["price_currency"], "MDL")
        self.assertEqual(items[0]["product_url"], "https://enter.online/ru/telefony/smartfony/samsung-galaxy-s24-fe")

    def test_parse_enter_html_dedupes_by_item_id(self) -> None:
        html = """
        <div class="product-item card product-card" data-gtm="{&quot;ecommerce&quot;:{&quot;currency&quot;:&quot;MDL&quot;,&quot;items&quot;:[{&quot;item_id&quot;:&quot;sku-1&quot;,&quot;price&quot;:5000,&quot;item_name&quot;:&quot;Phone X&quot;}]}}">
            <a href="/ru/telefony/smartfony/phone-x" class="stretched-link">Phone X</a>
        </div>
        <div class="product-item card product-card" data-gtm="{&quot;ecommerce&quot;:{&quot;currency&quot;:&quot;MDL&quot;,&quot;items&quot;:[{&quot;item_id&quot;:&quot;sku-1&quot;,&quot;price&quot;:5000,&quot;item_name&quot;:&quot;Phone X&quot;}]}}">
            <a href="/ru/telefony/smartfony/phone-x" class="stretched-link">Phone X</a>
        </div>
        """

        items = parse_enter_html(html, "https://enter.online")

        self.assertEqual(len(items), 1)

    def test_parse_enter_html_extracts_all_items_from_gtm_payload(self) -> None:
        html = """
        <div class="product-item card product-card" data-gtm="{&quot;ecommerce&quot;:{&quot;currency&quot;:&quot;MDL&quot;,&quot;items&quot;:[{&quot;item_id&quot;:&quot;sku-1&quot;,&quot;price&quot;:5000,&quot;item_name&quot;:&quot;Phone X&quot;},{&quot;item_id&quot;:&quot;sku-2&quot;,&quot;price&quot;:6500,&quot;item_name&quot;:&quot;Phone Y&quot;}]}}">
            <a href="/ru/telefony/smartfony/phone-x" class="product-link">Phone X</a>
            <a href="/ru/telefony/smartfony/phone-y" class="product-link">Phone Y</a>
        </div>
        """

        items = parse_enter_html(html, "https://enter.online")

        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["sku"], "sku-1")
        self.assertEqual(items[1]["sku"], "sku-2")

    @patch("app.enter_scraper._fetch_html")
    def test_fetch_enter_listings_crawls_pagination(self, fetch_mock) -> None:
        page_1 = """
        <a href="/ru/telefony/smartfony?page=2">2</a>
        <div class="product-item card product-card" data-gtm="{&quot;ecommerce&quot;:{&quot;currency&quot;:&quot;MDL&quot;,&quot;items&quot;:[{&quot;item_id&quot;:&quot;sku-1&quot;,&quot;price&quot;:5000,&quot;item_name&quot;:&quot;Phone X&quot;}]}}">
            <a href="/ru/telefony/smartfony/phone-x" class="stretched-link">Phone X</a>
        </div>
        """
        page_2 = """
        <div class="product-item card product-card" data-gtm="{&quot;ecommerce&quot;:{&quot;currency&quot;:&quot;MDL&quot;,&quot;items&quot;:[{&quot;item_id&quot;:&quot;sku-2&quot;,&quot;price&quot;:6500,&quot;item_name&quot;:&quot;Phone Y&quot;}]}}">
            <a href="/ru/telefony/smartfony/phone-y" class="stretched-link">Phone Y</a>
        </div>
        """

        def side_effect(url: str, timeout_seconds: int) -> str:
            if "page=2" in url:
                return page_2
            return page_1

        fetch_mock.side_effect = side_effect

        items = fetch_enter_listings(
            "https://enter.online/ru/telefony/smartfony",
            timeout_seconds=5,
            max_pages=2,
        )

        self.assertEqual(len(items), 2)
        self.assertEqual({item["sku"] for item in items}, {"sku-1", "sku-2"})


if __name__ == "__main__":
    unittest.main()
