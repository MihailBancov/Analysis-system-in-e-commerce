from __future__ import annotations

import asyncio
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.assistant import router as assistant_router
from app.api.routes.auth import router as auth_router
from app.api.routes.favorites import router as fav_router
from app.api.routes.health import router as health_router
from app.api.routes.products import router as products_router
from app.api.routes.root import router as root_router
from app.api.routes.sources import router as sources_router
from app.api.routes.admin import router as admin_router
from app.config import settings
from app.notifier import check_alerts_loop

def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    @app.on_event("startup")
    async def startup_event():
        asyncio.create_task(check_alerts_loop())

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(root_router)
    app.include_router(auth_router)
    app.include_router(fav_router)
    app.include_router(health_router)
    app.include_router(assistant_router)
    app.include_router(products_router)
    app.include_router(sources_router)
    app.include_router(admin_router)
    return app


app = create_app()
