"""Environment-backed settings for the Selin web API."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class APISettings:
    secret_key: str
    session_ttl_seconds: int = 60 * 60 * 24 * 7
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://localhost:3000")
    issuer: str = "tipway-selin-api"
    audience: str = "selin-web-api"

    @classmethod
    def from_env(cls) -> "APISettings":
        secret = os.getenv("SELIN_API_SECRET", "").strip()
        if len(secret.encode("utf-8")) < 32:
            raise RuntimeError(
                "SELIN_API_SECRET is missing or too short. Set a random secret of at least 32 bytes in .env."
            )
        try:
            ttl = int(os.getenv("SELIN_SESSION_TTL_SECONDS", str(60 * 60 * 24 * 7)))
        except ValueError as exc:
            raise RuntimeError("SELIN_SESSION_TTL_SECONDS must be an integer.") from exc
        if not 300 <= ttl <= 60 * 60 * 24 * 30:
            raise RuntimeError("SELIN_SESSION_TTL_SECONDS must be between 300 seconds and 30 days.")
        raw_origins = os.getenv(
            "SELIN_CORS_ORIGINS",
            "http://localhost:5173,http://localhost:3000",
        )
        origins = tuple(item.strip() for item in raw_origins.split(",") if item.strip())
        if not origins or "*" in origins:
            raise RuntimeError("Set explicit origins in SELIN_CORS_ORIGINS; wildcard CORS is not allowed.")
        return cls(secret_key=secret, session_ttl_seconds=ttl, cors_origins=origins)
