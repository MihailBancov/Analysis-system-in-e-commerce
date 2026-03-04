from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class InMemoryListingRepository:
    listings: dict[str, dict] = field(default_factory=dict)
    source_freshness: dict[str, str] = field(default_factory=dict)

    def upsert_listing(self, listing_id: str, listing_data: dict, last_updated_at: str) -> dict:
        existing = self.listings.get(listing_id, {})
        merged = {**existing, **listing_data, "lastUpdatedAt": last_updated_at}
        self.listings[listing_id] = merged
        return merged

    def touch_source(self, source: str, last_updated_at: str) -> None:
        self.source_freshness[source] = last_updated_at

    def get_source_freshness(self, source: str) -> str | None:
        return self.source_freshness.get(source)
