"""Authentication dependency for browser chat requests."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .security import verify_session

_bearer = HTTPBearer(auto_error=False)


def get_session_claims(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="A valid patient session is required.")
    try:
        return verify_session(credentials.credentials, request.app.state.api_settings)
    except ValueError:
        raise HTTPException(status_code=401, detail="Your session is invalid or expired. Please start a new session.")
