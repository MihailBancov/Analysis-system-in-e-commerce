# Frontend Web

Minimal frontend for the price aggregator.

## Run with Docker Compose

From repo root:

```bash
docker compose up -d --build frontend
```

Then open:

- Frontend: http://localhost:3000
- API docs: http://localhost:8000/docs

The frontend calls backend through `/api/*` and the Nginx proxy forwards it to the `api` service.
