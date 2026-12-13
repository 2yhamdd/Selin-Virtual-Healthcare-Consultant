"""Persistent conversation orchestration for channel adapters.

The database is the source of truth. LangGraph receives a restored snapshot
and ordered message history on every turn. Each invocation uses a fresh
checkpointer thread so an in-memory checkpointer is never mistaken for durable
conversation storage.
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, Optional

from .graph_bridge import ensure_patient_and_conversation
from .repository import SQLiteCoordinationRepository


MEDICAL_RECORD_FIELDS = (
    "previous_diagnosis",
    "diagnosis_status",
    "medical_history",
    "current_medications",
    "allergies",
    "previous_treatments",
    "previous_investigations",
)


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "model_dump"):
        return _json_safe(value.model_dump(exclude_none=True))
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


class PersistentConversationManager:
    """Persist patient identity, messages and graph state around each turn."""

    def __init__(self, repository: SQLiteCoordinationRepository, graph: Any):
        self.repository = repository
        self.graph = graph

    def process_turn(
        self,
        *,
        channel: str,
        external_user_id: str,
        external_thread_id: str,
        message: Any,
        external_message_id: Optional[str] = None,
        initial_state: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Persist an inbound message, invoke Selin, then persist the result.

        `external_user_id` must be stable and channel-provided: a verified
        WhatsApp sender number, authenticated website user ID, or a stable
        local terminal identity. Never use a display name as an identity key.
        """
        try:
            from langchain_core.messages import message_to_dict, messages_from_dict
        except ImportError as exc:  # pragma: no cover - depends on app environment
            raise RuntimeError("langchain-core is required for persistent chat turns") from exc

        if not channel or not external_user_id or not external_thread_id:
            raise ValueError("channel, external_user_id and external_thread_id are required")
        if not hasattr(message, "type"):
            raise TypeError("message must be a LangChain message object")

        working_state = dict(initial_state or {})
        working_state["channel"] = channel
        patient_id, conversation_id = ensure_patient_and_conversation(
            self.repository,
            working_state,
            external_thread_id=external_thread_id,
            external_user_id=external_user_id,
        )

        restored_state = self.repository.load_conversation_state(conversation_id)
        for key, value in working_state.items():
            if value is not None and key not in restored_state:
                restored_state[key] = value
        restored_state["channel"] = channel
        restored_state["thread_id"] = conversation_id

        longitudinal_record = self.repository.get_patient_medical_record(patient_id)
        for field in MEDICAL_RECORD_FIELDS:
            if restored_state.get(field) in (None, "", [], {}) and longitudinal_record.get(field) not in (None, "", [], {}):
                restored_state[field] = longitudinal_record[field]

        message_id = (
            f"{channel}:{external_message_id}" if external_message_id
            else getattr(message, "id", None) or str(uuid.uuid4())
        )
        if getattr(message, "id", None) != message_id:
            message = message.model_copy(update={"id": message_id})
        inserted = self.repository.append_message(
            conversation_id, message_id, message.type, message_to_dict(message)
        )

        stored = self.repository.list_messages(conversation_id)
        history = messages_from_dict([item["message"] for item in stored])
        if not inserted:
            # Webhook retries must not create duplicate assistant replies. If
            # this inbound message already has a later assistant response,
            # return the saved state. If it was persisted before a failed graph
            # call, retry processing it instead.
            message_position = next(
                (index for index, item in enumerate(stored) if item["message_id"] == message_id),
                -1,
            )
            saved = self.repository.load_conversation_state(conversation_id)
            already_answered = bool(saved) and any(
                item["message_type"] == "ai" for item in stored[message_position + 1:]
            )
            if already_answered:
                saved["messages"] = history
                return {
                    "state": saved,
                    "patient_id": patient_id,
                    "conversation_id": conversation_id,
                    "duplicate": True,
                }
        restored_state["messages"] = history

        invocation_id = f"{conversation_id}:{uuid.uuid4()}"
        result = self.graph.invoke(
            restored_state,
            config={"configurable": {"thread_id": invocation_id}},
        )

        for result_message in result.get("messages", []):
            result_message_id = getattr(result_message, "id", None) or str(uuid.uuid4())
            if getattr(result_message, "id", None) != result_message_id:
                result_message = result_message.model_copy(update={"id": result_message_id})
            self.repository.append_message(
                conversation_id,
                result_message_id,
                result_message.type,
                message_to_dict(result_message),
            )

        snapshot = {
            key: _json_safe(value)
            for key, value in result.items()
            if key != "messages"
        }
        snapshot["thread_id"] = conversation_id
        snapshot["channel"] = channel
        self.repository.save_conversation_state(
            conversation_id,
            snapshot,
            status=snapshot.get("conversation_status") or "active",
        )

        # Update patient demographics/profile through the same stable identity.
        ensure_patient_and_conversation(
            self.repository,
            result,
            external_thread_id=external_thread_id,
            external_user_id=external_user_id,
        )
        self.repository.save_patient_medical_record(
            patient_id,
            {field: result.get(field) for field in MEDICAL_RECORD_FIELDS},
            actor_type="selin_extraction",
            actor_id=conversation_id,
        )

        return {
            "state": result, "patient_id": patient_id,
            "conversation_id": conversation_id, "duplicate": False,
        }

    def get_history(self, conversation_id: str) -> list[dict]:
        return self.repository.list_messages(conversation_id)
