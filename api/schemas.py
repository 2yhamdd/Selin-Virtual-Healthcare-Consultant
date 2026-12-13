"""Validated request and response schemas for the public patient API."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SessionCreateResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    session_id: str


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=8000)
    message_id: str | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message must not be blank.")
        return value.strip()


class ChatResponse(BaseModel):
    reply: str
    session_id: str
    duplicate: bool = False
    language: str | None = None
    urgency_level: str | None = None


class HealthResponse(BaseModel):
    status: str
    service: str
