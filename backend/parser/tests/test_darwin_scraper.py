import unittest
from unittest.mock import patch

from app.darwin_scraper import _crawl_category, _extract_pagination_urls, _with_page_query, parse_darwin_html_fallback


class DarwinScraperTests(unittest.TestCase):
    def test_with_page_query_builds_expected_url(self) -> None:
        self.assertEqual(_with_page_query("https://darwin.md/ru/telefoane", 1), "https://darwin.md/ru/telefoane")
        self.assertEqual(
            _with_page_query("https://darwin.md/ru/telefoane", 3),
            "https://darwin.md/ru/telefoane?page=3",
        )
        self.assertEqual(
            _with_page_query("https://darwin.md/ru/telefoane?sort=price", 2),
            "https://darwin.md/ru/telefoane?sort=price&page=2",
        )

    def test_extract_pagination_urls_for_same_category(self) -> None:
        html = """
        <a href="/ru/telefoane?page=2">2</a>
        <a href="https://darwin.md/ru/telefoane?page=3">3</a>
        <a href="/ru/gaming?page=2">other category</a>
        """
        urls = _extract_pagination_urls(html, "https://darwin.md/ru/telefoane")

        self.assertEqual(
            urls,
            [
                "https://darwin.md/ru/telefoane?page=2",
                "https://darwin.md/ru/telefoane?page=3",
            ],
        )

    def test_parse_darwin_html_fallback_extracts_inline_fragment(self) -> None:
        html = """
        <script>
        window.products=[{"name":"Phone Fallback","brand":"BrandX","price":"10999","priceCurrency":"MDL","url":"/ru/product/phone-fallback","availability":"https://schema.org/InStock"}]
        </script>
        """

        products = parse_darwin_html_fallback(html, "https://darwin.md/ru")

        self.assertEqual(len(products), 1)
        self.assertEqual(products[0]["name"], "Phone Fallback")
        self.assertEqual(products[0]["brand"], "BrandX")
        self.assertEqual(products[0]["price"], 10999.0)
        self.assertEqual(products[0]["url"], "https://darwin.md/ru/product/phone-fallback")

        categorized = parse_darwin_html_fallback(
            html,
            "https://darwin.md/ru",
            category="Фото | Видео | Влоги",
        )
        self.assertEqual(categorized[0]["category"], "Фото | Видео | Влоги")

    def test_parse_darwin_html_fallback_extracts_ga4_product_link(self) -> None:
        html = """
        <div class="product-img lazy-image">
            <img data-src="https://darwin.md/media/iphone17-thumb.webp" alt="iPhone" />
        </div>
        <a
            data-ga4="{&quot;event&quot;:&quot;select_item&quot;,&quot;ecommerce&quot;:{&quot;currency&quot;:&quot;MDL&quot;,&quot;items&quot;:[{&quot;item_id&quot;:&quot;00-01284713-001&quot;,&quot;price&quot;:26699,&quot;item_name&quot;:&quot;Apple iPhone 17 Pro 256 GB Silver&quot;}]}}"
            href="/ru/product/iphone-17-pro"
            class="d-block stretched-link text-white text-decoration-none product-link"
        >
        </a>
        """

        html = html.replace(
            '&quot;item_name&quot;:&quot;Apple iPhone 17 Pro 256 GB Silver&quot;',
            '&quot;item_name&quot;:&quot;Apple iPhone 17 Pro 256 GB Silver&quot;,&quot;item_brand&quot;:&quot;Apple&quot;',
        )

        products = parse_darwin_html_fallback(html, "https://darwin.md/ru", category="Телефоны | Планшеты")

        self.assertEqual(len(products), 1)
        self.assertEqual(products[0]["name"], "Apple iPhone 17 Pro 256 GB Silver")
        self.assertEqual(products[0]["price"], 26699.0)
        self.assertEqual(products[0]["productId"], "00-01284713-001")
        self.assertEqual(products[0]["brand"], "Apple")
        self.assertEqual(products[0]["url"], "https://darwin.md/ru/product/iphone-17-pro")
        self.assertEqual(products[0]["category"], "Телефоны | Планшеты")
        self.assertEqual(products[0]["imageUrl"], "https://darwin.md/media/iphone17-thumb.webp")

    def test_parse_darwin_html_fallback_extracts_anchor_card(self) -> None:
        html = """
        <a href="/ru/product/laptop-card">Laptop Card</a>
        <div class="price">12999 MDL</div>
        """

        products = parse_darwin_html_fallback(html, "https://darwin.md/ru")

        self.assertEqual(len(products), 1)
        self.assertEqual(products[0]["name"], "Laptop Card")
        self.assertEqual(products[0]["currency"], "MDL")

    @patch("app.darwin_scraper._parse_page", return_value=[])
    @patch("app.darwin_scraper._fetch_html", return_value="<html></html>")
    def test_crawl_category_accepts_none_page_limit(self, _fetch_mock, _parse_mock) -> None:
        products = _crawl_category(
            category_name="Телефоны | Планшеты",
            category_url="https://darwin.md/ru/telefoane",
            timeout_seconds=5,
            max_pages_per_category=None,
        )

        self.assertEqual(products, [])

    @patch("app.darwin_scraper._parse_page")
    @patch("app.darwin_scraper._fetch_html")
    def test_crawl_category_uses_sequential_page_fallback_without_links(self, fetch_mock, parse_mock) -> None:
        fetch_mock.return_value = "<html><body>no pagination links</body></html>"

        def parse_side_effect(_html: str, page_url: str, _category: str | None):
            if "page=3" in page_url:
                return []
            return [{"listingId": page_url, "name": "item", "url": page_url}]

        parse_mock.side_effect = parse_side_effect

        products = _crawl_category(
            category_name="Телефоны | Планшеты",
            category_url="https://darwin.md/ru/telefoane",
            timeout_seconds=5,
            max_pages_per_category=3,
        )

        self.assertEqual(len(products), 2)
        fetched_urls = [args[0] for args, _kwargs in fetch_mock.call_args_list]
        self.assertIn("https://darwin.md/ru/telefoane", fetched_urls)
        self.assertIn("https://darwin.md/ru/telefoane?page=2", fetched_urls)


if __name__ == "__main__":
    unittest.main()
