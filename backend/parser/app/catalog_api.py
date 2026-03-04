from __future__ import annotations

from .api_contract import problem_details, success_response
from .repository import InMemoryListingRepository


def search_products(repository: InMemoryListingRepository, query: str) -> dict:
    query_lower = query.lower()
    matches = [
        listing
        for listing in repository.listings.values()
        if query_lower in str(listing.get("title") or listing.get("name", "")).lower()
    ]
    return success_response({"items": matches, "count": len(matches)})


def get_product_detail(repository: InMemoryListingRepository, listing_id: str) -> dict:
    listing = repository.listings.get(listing_id)
    if listing is None:
        return problem_details(
            title="Not Found",
            status=404,
            detail=f"listing '{listing_id}' not found",
            instance=f"/api/v1/products/{listing_id}",
        )
    return success_response(listing)


def compare_products(repository: InMemoryListingRepository, listing_ids: list[str]) -> dict:
    compared = [repository.listings[listing_id] for listing_id in listing_ids if listing_id in repository.listings]
    return success_response({"items": compared, "count": len(compared)})
