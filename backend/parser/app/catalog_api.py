from __future__ import annotations

from .api_contract import problem_details, success_response
from .repository import InMemoryListingRepository


def search_products(repository: InMemoryListingRepository, query: str) -> dict:
    matches = repository.search_listings(query)
    return success_response({"items": matches, "count": len(matches)})


def get_product_detail(repository: InMemoryListingRepository, listing_id: str) -> dict:
    listing = repository.get_listing(listing_id)
    if listing is None:
        return problem_details(
            title="Not Found",
            status=404,
            detail=f"listing '{listing_id}' not found",
            instance=f"/api/v1/products/{listing_id}",
        )
    return success_response(listing)


def compare_products(repository: InMemoryListingRepository, listing_ids: list[str]) -> dict:
    compared = repository.get_listings_by_ids(listing_ids)
    return success_response({"items": compared, "count": len(compared)})
