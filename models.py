"""Domain models for Selin's channel-independent coordination layer."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TicketType(str, Enum):
    APPOINTMENT = "appointment_request"
    MEDICAL_REVIEW = "medical_review"
    HUMAN_INTERVENTION = "human_intervention"
    EMERGENCY_ESCALATION = "emergency_escalation"


class TicketStatus(str, Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    AWAITING_DOCUMENTS = "awaiting_documents"
    DOCUMENTS_RECEIVED = "documents_received"
    UNDER_REVIEW = "under_review"
    UNDER_MEDICAL_REVIEW = "under_medical_review"
    PENDING_PATIENT = "pending_patient"
    RESPONSE_AVAILABLE = "response_available"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    CLOSED = "closed"


class NotificationStatus(str, Enum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    FAILED = "failed"


@dataclass(frozen=True)
class PatientInput:
    name: Optional[str] = None
    age: Optional[int] = None
    country: Optional[str] = None
    city: Optional[str] = None
    whatsapp_number: Optional[str] = None
    email: Optional[str] = None
    preferred_language: Optional[str] = None
    profile: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConversationInput:
    channel: str
    external_thread_id: str
    status: str = "active"


@dataclass(frozen=True)
class TicketCreateInput:
    ticket_type: TicketType
    patient_id: str
    conversation_id: str
    payload: Dict[str, Any]
    idempotency_key: str
    priority: str = "normal"
    status: Optional[TicketStatus] = None


@dataclass(frozen=True)
class AttachmentInput:
    patient_id: str
    conversation_id: str
    source_channel: str
    source_message_id: str
    original_filename: str
    mime_type: str
    size_bytes: int
    storage_key: Optional[str] = None
    sha256: Optional[str] = None
    ticket_id: Optional[str] = None
    processing_status: str = "received"


@dataclass
class Ticket:
    ticket_pk: str
    ticket_id: str
    ticket_type: str
    status: str
    priority: str
    patient_id: str
    conversation_id: str
    payload: Dict[str, Any]
    idempotency_key: str
    assigned_coordinator: Optional[str]
    created_at: str
    updated_at: str


@dataclass
class TicketEvent:
    event_id: str
    ticket_id: str
    event_type: str
    actor_type: str
    actor_id: Optional[str]
    from_status: Optional[str]
    to_status: Optional[str]
    details: Dict[str, Any]
    created_at: str


@dataclass
class Attachment:
    attachment_id: str
    patient_id: str
    conversation_id: str
    ticket_id: Optional[str]
    source_channel: str
    source_message_id: str
    original_filename: str
    mime_type: str
    size_bytes: int
    storage_key: Optional[str]
    sha256: Optional[str]
    processing_status: str
    received_at: str


@dataclass
class NotificationOutboxItem:
    notification_id: str
    ticket_id: str
    recipient: str
    channel: str
    event_type: str
    payload: Dict[str, Any]
    status: str
    attempts: int
    provider_message_id: Optional[str]
    last_error: Optional[str]
    created_at: str
    updated_at: str


def to_dict(value: Any) -> Dict[str, Any]:
    if hasattr(value, "__dataclass_fields__"):
        return asdict(value)
    raise TypeError(f"Expected dataclass, got {type(value)!r}")
