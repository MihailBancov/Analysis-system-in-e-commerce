# API Service (FastAPI)

## Run locally

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## Endpoints

- `GET /` - service info
- `GET /health` - health check
- `GET /products` - list products from PostgreSQL
	- Query params: `source` (`darwin|enter|bomba`), `q`, `category`, `brand`, `availability`, `min_price`, `max_price`, `has_darwin`, `has_enter`, `has_bomba`, `sort` (`updated_desc|price_asc|price_desc`), `limit`, `offset`
- `GET /products/{listing_id}` - get one product by id
- `GET /products/categories` - list categories with counts
- `GET /products/filters` - aggregated filter metadata (`categories`, `brands`, `availabilities`, `priceRange`)
	- Categories are canonicalized (grouped) so repeated marketplace-specific names are merged
- `GET /sources/freshness` - latest parsed timestamp per source
- `GET /docs` - Swagger UI

## Environment

Copy `.env.example` to `.env` and adjust values if needed.
