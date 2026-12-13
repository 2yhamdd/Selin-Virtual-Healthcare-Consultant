"""Patient session and chat endpoints."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from langchain_core.messages import AIMessage, HumanMessage
from starlette.concurrency import run_in_threadpool

from coordination import PersistentConversationManager
from ..dependencies import get_session_claims
from ..schemas import ChatRequest, ChatResponse, SessionCreateResponse
from ..security import issue_session

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["patient chat"])


def _latest_reply(messages: list[Any]) -> str:
    for item in reversed(messages):
        if isinstance(item, AIMessage):
            content = item.content
            if isinstance(content, str):
                return content
            return str(content)
    raise RuntimeError("Selin did not return an assistant message.")


@router.post("/sessions", response_model=SessionCreateResponse, status_code=201)
def create_session(request: Request, response: Response) -> SessionCreateResponse:
    settings = request.app.state.api_settings
    response.headers["Cache-Control"] = "no-store"
    token, session_id, _ = issue_session(settings)
    return SessionCreateResponse(
        access_token=token,
        expires_in=settings.session_ttl_seconds,
        session_id=session_id,
    )


@router.post("/chat", response_model=ChatResponse)
async def chat(
    body: ChatRequest,
    request: Request,
    response: Response,
    claims: dict = Depends(get_session_claims),
) -> ChatResponse:
    response.headers["Cache-Control"] = "no-store"
    manager: PersistentConversationManager = request.app.state.conversation_manager
    session_id = claims["sub"]
    thread_id = claims["thread_id"]

    # Serialize turns for one browser session so simultaneous requests cannot
    # interleave message history. Different sessions remain independently usable.
    lock_map: dict[str, asyncio.Lock] = request.app.state.session_locks
    lock = lock_map.get(session_id)
    if lock is None:
        async with request.app.state.session_locks_guard:
            lock = lock_map.setdefault(session_id, asyncio.Lock())

    async with lock:
        try:
            result = await run_in_threadpool(
                manager.process_turn,
                channel="web",
                external_user_id=f"web:{session_id}",
                external_thread_id=thread_id,
                message=HumanMessage(content=body.message),
                external_message_id=body.message_id,
                initial_state={"channel": "web"},
            )
            state = result["state"]
            reply = _latest_reply(state.get("messages", []))
            return ChatResponse(
                reply=reply,
                session_id=session_id,
                duplicate=bool(result.get("duplicate", False)),
                language=state.get("language"),
                urgency_level=state.get("urgency_level"),
            )
        except Exception:
            logger.exception("Selin chat turn failed for session %s", session_id)
            raise HTTPException(
                status_code=503,
                detail="Selin could not process this message right now. Please try again shortly.",
            )
