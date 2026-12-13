"""FastAPI application for Selin's website chat adapter.

Run locally with: uvicorn main:app --reload
This is a development integration; do not expose it publicly with SQLite or
without the production security controls documented in API_SETUP_PHASE5.md.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import logging
import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.config import APISettings
from api.routes.chat import router as chat_router
from api.routes.health import router as health_router
from coordination import CoordinationSettings, PersistentConversationManager, SQLiteCoordinationRepository
from graph import agent

load_dotenv()
logger = logging.getLogger("selin.api")


def create_app(*, graph_override=None, api_settings: APISettings | None = None, coordination_settings: CoordinationSettings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings = api_settings or APISettings.from_env()
        db_settings = coordination_settings or CoordinationSettings.from_env()
        repository = SQLiteCoordinationRepository(db_settings.database_path)
        app.state.api_settings = settings
        app.state.repository = repository
        app.state.conversation_manager = PersistentConversationManager(
            repository, graph_override or agent
        )
        app.state.session_locks = {}
        app.state.session_locks_guard = asyncio.Lock()
        logger.info("Selin API started; persistence database: %s", db_settings.database_path)
        try:
            yield
        finally:
            repository.close()
            logger.info("Selin API stopped")

    app = FastAPI(
        title="Selin Patient Coordination API",
        description=(
            "Website adapter for TipWay's Selin AI coordinator. "
            "Patient sessions are isolated and persisted through the existing coordination repository."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )

    # CORS is a browser policy, not authentication. Use exact trusted origins.
    origins = api_settings.cors_origins if api_settings else tuple(
        item.strip()
        for item in os.getenv(
            "SELIN_CORS_ORIGINS",
            "http://localhost:5173,http://localhost:3000",
        ).split(",")
        if item.strip()
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(origins),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.include_router(health_router)
    app.include_router(chat_router)
    return app


app = create_app()
