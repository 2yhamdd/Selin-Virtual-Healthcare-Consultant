"""Signed, short-lived browser conversation sessions."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import uuid
from typing import Any

import jwt
from jwt import InvalidTokenError

from .config import APISettings


def issue_session(settings: APISettings) -> tuple[str, str, str]:
    """Create opaque patient/session and conversation identifiers inside a signed token."""
    now = datetime.now(timezone.utc)
    session_id = str(uuid.uuid4())
    conversation_key = str(uuid.uuid4())
    payload = {
        "sub": session_id,
        "thread_id": conversation_key,
        "scope": "patient:chat",
        "iat": now,
        "exp": now + timedelta(seconds=settings.session_ttl_seconds),
        "iss": settings.issuer,
        "aud": settings.audience,
    }
    token = jwt.encode(payload, settings.secret_key, algorithm="HS256")
    return token, session_id, conversation_key


def verify_session(token: str, settings: APISettings) -> dict[str, Any]:
    try:
        claims = jwt.decode(
            token,
            settings.secret_key,
            algorithms=["HS256"],
            issuer=settings.issuer,
            audience=settings.audience,
            options={"require": ["sub", "thread_id", "iat", "exp", "iss", "aud"]},
        )
    except InvalidTokenError as exc:
        raise ValueError("Invalid or expired session token.") from exc
    if claims.get("scope") != "patient:chat":
        raise ValueError("Session token does not permit patient chat.")
    return claims
