"""SQLite development repository. The service layer is repository-agnostic.

A PostgreSQL/Supabase repository can implement the same methods later without
changing Selin's conversation or ticket business logic.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import (
    AttachmentInput,
    ConversationInput,
    NotificationOutboxItem,
    PatientInput,
    Ticket,
    TicketCreateInput,
    TicketEvent,
    utc_now,
)


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS patients (
    patient_id TEXT PRIMARY KEY,
    name TEXT,
    age INTEGER,
    country TEXT,
    city TEXT,
    whatsapp_number TEXT UNIQUE,
    email TEXT,
    preferred_language TEXT,
    profile_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversations (
    conversation_id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL REFERENCES patients(patient_id),
    channel TEXT NOT NULL,
    external_thread_id TEXT NOT NULL,
    status TEXT NOT NULL,
    state_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(channel, external_thread_id)
);
CREATE TABLE IF NOT EXISTS external_identities (
    identity_id TEXT PRIMARY KEY,
    channel TEXT NOT NULL,
    external_user_id TEXT NOT NULL,
    patient_id TEXT NOT NULL REFERENCES patients(patient_id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(channel, external_user_id)
);
CREATE INDEX IF NOT EXISTS idx_external_identity_patient ON external_identities(patient_id);
CREATE TABLE IF NOT EXISTS conversation_messages (
    row_id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id),
    message_id TEXT NOT NULL,
    message_type TEXT NOT NULL,
    message_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(conversation_id, message_id)
);
CREATE INDEX IF NOT EXISTS idx_conversation_messages_order
    ON conversation_messages(conversation_id, row_id);
CREATE TABLE IF NOT EXISTS patient_medical_records (
    patient_id TEXT PRIMARY KEY REFERENCES patients(patient_id),
    record_json TEXT NOT NULL DEFAULT '{}',
    version INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS patient_record_events (
    event_id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL REFERENCES patients(patient_id),
    event_type TEXT NOT NULL,
    actor_type TEXT NOT NULL,
    actor_id TEXT,
    changed_fields_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_patient_record_events_patient
    ON patient_record_events(patient_id, created_at);
CREATE TABLE IF NOT EXISTS tickets (
    ticket_pk TEXT PRIMARY KEY,
    ticket_id TEXT NOT NULL UNIQUE,
    ticket_type TEXT NOT NULL,
    status TEXT NOT NULL,
    priority TEXT NOT NULL,
    patient_id TEXT NOT NULL REFERENCES patients(patient_id),
    conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id),
    payload_json TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    assigned_coordinator TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tickets_patient ON tickets(patient_id, created_at);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status, created_at);
CREATE TABLE IF NOT EXISTS ticket_events (
    event_id TEXT PRIMARY KEY,
    ticket_id TEXT NOT NULL REFERENCES tickets(ticket_id),
    event_type TEXT NOT NULL,
    actor_type TEXT NOT NULL,
    actor_id TEXT,
    from_status TEXT,
    to_status TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ticket_events_ticket ON ticket_events(ticket_id, created_at);
CREATE TABLE IF NOT EXISTS attachments (
    attachment_id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL REFERENCES patients(patient_id),
    conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id),
    ticket_id TEXT REFERENCES tickets(ticket_id),
    source_channel TEXT NOT NULL,
    source_message_id TEXT NOT NULL UNIQUE,
    original_filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    storage_key TEXT,
    sha256 TEXT,
    processing_status TEXT NOT NULL,
    received_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notification_outbox (
    notification_id TEXT PRIMARY KEY,
    ticket_id TEXT NOT NULL REFERENCES tickets(ticket_id),
    recipient TEXT NOT NULL,
    channel TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    provider_message_id TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(ticket_id, recipient, event_type)
);
CREATE INDEX IF NOT EXISTS idx_outbox_status ON notification_outbox(status, created_at);
"""


class SQLiteCoordinationRepository:
    """Persistent local repository used until a production DB is connected."""

    def __init__(self, database_path: str = "./data/selin_coordination.sqlite3"):
        self.database_path = database_path
        self._lock = threading.RLock()
        if database_path != ":memory:":
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(
            database_path,
            check_same_thread=False,
            isolation_level=None,
        )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.execute("PRAGMA journal_mode = WAL")
        self._connection.executescript(SCHEMA)
        # Additive migration for SQLite files created before Phase 4.
        columns = {row["name"] for row in self._connection.execute(
            "PRAGMA table_info(conversations)"
        )}
        if "state_json" not in columns:
            self._connection.execute(
                "ALTER TABLE conversations ADD COLUMN state_json TEXT NOT NULL DEFAULT '{}'"
            )

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def _json(self, value: Dict[str, Any]) -> str:
        return json.dumps(value or {}, ensure_ascii=False, separators=(",", ":"))

    def _ticket_from_row(self, row: sqlite3.Row) -> Ticket:
        return Ticket(
            ticket_pk=row["ticket_pk"], ticket_id=row["ticket_id"],
            ticket_type=row["ticket_type"], status=row["status"],
            priority=row["priority"], patient_id=row["patient_id"],
            conversation_id=row["conversation_id"],
            payload=json.loads(row["payload_json"]),
            idempotency_key=row["idempotency_key"],
            assigned_coordinator=row["assigned_coordinator"],
            created_at=row["created_at"], updated_at=row["updated_at"],
        )

    def upsert_patient(self, patient: PatientInput) -> str:
        now = utc_now()
        with self._lock:
            conn = self._connection
            if patient.whatsapp_number:
                existing = conn.execute(
                    "SELECT patient_id, profile_json FROM patients WHERE whatsapp_number=?",
                    (patient.whatsapp_number,),
                ).fetchone()
            else:
                existing = None
            if existing:
                old_profile = json.loads(existing["profile_json"] or "{}")
                old_profile.update({
                    key: value for key, value in (patient.profile or {}).items()
                    if value not in (None, "")
                })
                conn.execute(
                    """UPDATE patients SET name=COALESCE(?,name), age=COALESCE(?,age),
                    country=COALESCE(?,country), city=COALESCE(?,city),
                    email=COALESCE(?,email), preferred_language=COALESCE(?,preferred_language),
                    profile_json=?, updated_at=? WHERE patient_id=?""",
                    (patient.name, patient.age, patient.country, patient.city,
                     patient.email, patient.preferred_language, self._json(old_profile),
                     now, existing["patient_id"]),
                )
                return existing["patient_id"]
            patient_id = str(uuid.uuid4())
            conn.execute(
                """INSERT INTO patients(patient_id,name,age,country,city,whatsapp_number,
                email,preferred_language,profile_json,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (patient_id, patient.name, patient.age, patient.country, patient.city,
                 patient.whatsapp_number, patient.email, patient.preferred_language,
                 self._json(patient.profile), now, now),
            )
            return patient_id

    def get_or_create_patient_for_identity(
        self, channel: str, external_user_id: str, patient: PatientInput
    ) -> str:
        """Resolve a stable channel identity to a patient without unsafe guessing."""
        if not channel or not external_user_id:
            raise ValueError("channel and external_user_id are required")
        now = utc_now()
        with self._lock:
            conn = self._connection
            identity = conn.execute(
                "SELECT patient_id FROM external_identities WHERE channel=? AND external_user_id=?",
                (channel, external_user_id),
            ).fetchone()
            if identity:
                patient_id = identity["patient_id"]
                self.update_patient(patient_id, patient)
                conn.execute(
                    "UPDATE external_identities SET updated_at=? WHERE channel=? AND external_user_id=?",
                    (now, channel, external_user_id),
                )
                return patient_id

            patient_id = None
            # A WhatsApp identity is the verified sender number from the webhook.
            if channel == "whatsapp" and patient.whatsapp_number:
                existing = self.get_patient_by_whatsapp_number(patient.whatsapp_number)
                if existing:
                    patient_id = existing["patient_id"]
                    self.update_patient(patient_id, patient)
            if patient_id is None:
                patient_id = self.upsert_patient(patient)
            conn.execute(
                """INSERT INTO external_identities(identity_id,channel,external_user_id,
                patient_id,created_at,updated_at) VALUES(?,?,?,?,?,?)""",
                (str(uuid.uuid4()), channel, external_user_id, patient_id, now, now),
            )
            return patient_id

    def append_message(
        self, conversation_id: str, message_id: str, message_type: str,
        message_payload: Dict[str, Any],
    ) -> bool:
        """Store one serialized LangChain message; repeated IDs are ignored."""
        if not message_id or not message_type:
            raise ValueError("message_id and message_type are required")
        with self._lock:
            cursor = self._connection.execute(
                """INSERT OR IGNORE INTO conversation_messages
                (conversation_id,message_id,message_type,message_json,created_at)
                VALUES(?,?,?,?,?)""",
                (conversation_id, message_id, message_type, self._json(message_payload), utc_now()),
            )
            return cursor.rowcount == 1

    def list_messages(self, conversation_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """SELECT message_id,message_type,message_json,created_at
                FROM conversation_messages WHERE conversation_id=? ORDER BY row_id""",
                (conversation_id,),
            ).fetchall()
            return [
                {"message_id": row["message_id"], "message_type": row["message_type"],
                 "message": json.loads(row["message_json"]), "created_at": row["created_at"]}
                for row in rows
            ]

    def save_conversation_state(
        self, conversation_id: str, state: Dict[str, Any], status: Optional[str] = None
    ) -> None:
        now = utc_now()
        with self._lock:
            if status is None:
                self._connection.execute(
                    "UPDATE conversations SET state_json=?,updated_at=? WHERE conversation_id=?",
                    (self._json(state), now, conversation_id),
                )
            else:
                self._connection.execute(
                    "UPDATE conversations SET state_json=?,status=?,updated_at=? WHERE conversation_id=?",
                    (self._json(state), status, now, conversation_id),
                )

    def load_conversation_state(self, conversation_id: str) -> Dict[str, Any]:
        with self._lock:
            row = self._connection.execute(
                "SELECT state_json FROM conversations WHERE conversation_id=?",
                (conversation_id,),
            ).fetchone()
            return json.loads(row["state_json"] or "{}") if row else {}

    def save_patient_medical_record(
        self, patient_id: str, record: Dict[str, Any],
        actor_type: str = "system", actor_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Merge patient-reported longitudinal medical facts and audit field names."""
        allowed = {
            "previous_diagnosis", "diagnosis_status", "medical_history",
            "current_medications", "allergies", "previous_treatments",
            "previous_investigations",
        }
        incoming = {k: v for k, v in record.items() if k in allowed and v not in (None, "", [], {})}
        with self._lock:
            conn = self._connection
            row = conn.execute(
                "SELECT record_json,version FROM patient_medical_records WHERE patient_id=?",
                (patient_id,),
            ).fetchone()
            existing = json.loads(row["record_json"]) if row else {}
            changed = [key for key, value in incoming.items() if existing.get(key) != value]
            if not changed:
                return existing
            merged = dict(existing)
            merged.update(incoming)
            version = (row["version"] + 1) if row else 1
            conn.execute(
                """INSERT INTO patient_medical_records(patient_id,record_json,version,updated_at)
                VALUES(?,?,?,?) ON CONFLICT(patient_id) DO UPDATE SET
                record_json=excluded.record_json,version=excluded.version,updated_at=excluded.updated_at""",
                (patient_id, self._json(merged), version, utc_now()),
            )
            conn.execute(
                """INSERT INTO patient_record_events(event_id,patient_id,event_type,actor_type,
                actor_id,changed_fields_json,created_at) VALUES(?,?,?,?,?,?,?)""",
                (str(uuid.uuid4()), patient_id, "medical_record_updated", actor_type, actor_id,
                 json.dumps(changed, ensure_ascii=False), utc_now()),
            )
            return merged

    def get_patient_medical_record(self, patient_id: str) -> Dict[str, Any]:
        with self._lock:
            row = self._connection.execute(
                "SELECT record_json FROM patient_medical_records WHERE patient_id=?",
                (patient_id,),
            ).fetchone()
            return json.loads(row["record_json"]) if row else {}

    def list_patient_record_events(self, patient_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM patient_record_events WHERE patient_id=? ORDER BY created_at,event_id",
                (patient_id,),
            ).fetchall()
            return [
                {**dict(row), "changed_fields": json.loads(row["changed_fields_json"])}
                for row in rows
            ]

    def get_conversation_by_external_thread(
        self, channel: str, external_thread_id: str
    ) -> Optional[Dict[str, Any]]:
        """Return an existing conversation for a stable channel/thread pair."""
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM conversations WHERE channel=? AND external_thread_id=?",
                (channel, external_thread_id),
            ).fetchone()
            return dict(row) if row else None

    def get_patient_by_whatsapp_number(self, whatsapp_number: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM patients WHERE whatsapp_number=?", (whatsapp_number,)
            ).fetchone()
            if not row:
                return None
            result = dict(row)
            result["profile"] = json.loads(result.pop("profile_json"))
            return result

    def update_patient(self, patient_id: str, patient: PatientInput) -> None:
        """Merge newly extracted profile fields into an existing patient."""
        now = utc_now()
        with self._lock:
            row = self._connection.execute(
                "SELECT profile_json FROM patients WHERE patient_id=?", (patient_id,)
            ).fetchone()
            if not row:
                raise KeyError(f"Patient not found: {patient_id}")
            profile = json.loads(row["profile_json"] or "{}")
            profile.update({
                key: value for key, value in (patient.profile or {}).items()
                if value not in (None, "")
            })
            self._connection.execute(
                """UPDATE patients SET name=COALESCE(?,name), age=COALESCE(?,age),
                country=COALESCE(?,country), city=COALESCE(?,city),
                whatsapp_number=COALESCE(?,whatsapp_number),
                email=COALESCE(?,email), preferred_language=COALESCE(?,preferred_language),
                profile_json=?, updated_at=? WHERE patient_id=?""",
                (patient.name, patient.age, patient.country, patient.city,
                 patient.whatsapp_number, patient.email, patient.preferred_language,
                 self._json(profile), now, patient_id),
            )

    def get_patient(self, patient_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM patients WHERE patient_id=?", (patient_id,)
            ).fetchone()
            if not row:
                return None
            result = dict(row)
            result["profile"] = json.loads(result.pop("profile_json"))
            return result

    def get_or_create_conversation(self, patient_id: str, item: ConversationInput) -> str:
        now = utc_now()
        with self._lock:
            row = self._connection.execute(
                "SELECT conversation_id FROM conversations WHERE channel=? AND external_thread_id=?",
                (item.channel, item.external_thread_id),
            ).fetchone()
            if row:
                self._connection.execute(
                    "UPDATE conversations SET patient_id=?,status=?,updated_at=? WHERE conversation_id=?",
                    (patient_id, item.status, now, row["conversation_id"]),
                )
                return row["conversation_id"]
            conversation_id = str(uuid.uuid4())
            self._connection.execute(
                """INSERT INTO conversations(conversation_id,patient_id,channel,
                external_thread_id,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?)""",
                (conversation_id, patient_id, item.channel, item.external_thread_id,
                 item.status, now, now),
            )
            return conversation_id

    def create_ticket_with_notification(
        self,
        item: TicketCreateInput,
        initial_status: str,
        recipient: str,
        notification_payload: Dict[str, Any],
        event_details: Optional[Dict[str, Any]] = None,
    ) -> Ticket:
        now = utc_now()
        with self._lock:
            conn = self._connection
            conn.execute("BEGIN IMMEDIATE")
            try:
                existing = conn.execute(
                    "SELECT * FROM tickets WHERE idempotency_key=?",
                    (item.idempotency_key,),
                ).fetchone()
                if existing:
                    conn.execute("COMMIT")
                    return self._ticket_from_row(existing)

                date_key = datetime.now(timezone.utc).strftime("%Y%m%d")
                counter_key = f"{item.ticket_type.value}:{date_key}"
                conn.execute("CREATE TABLE IF NOT EXISTS ticket_counters(counter_key TEXT PRIMARY KEY, value INTEGER NOT NULL)")
                counter = conn.execute(
                    "SELECT value FROM ticket_counters WHERE counter_key=?", (counter_key,)
                ).fetchone()
                sequence = (counter["value"] + 1) if counter else 1
                conn.execute(
                    "INSERT INTO ticket_counters(counter_key,value) VALUES(?,?) "
                    "ON CONFLICT(counter_key) DO UPDATE SET value=excluded.value",
                    (counter_key, sequence),
                )
                prefix = {
                    "appointment_request": "APT",
                    "medical_review": "MED",
                    "human_intervention": "HUM",
                    "emergency_escalation": "EMG",
                }[item.ticket_type.value]
                ticket_id = f"TW-{prefix}-{date_key}-{sequence:05d}"
                ticket_pk = str(uuid.uuid4())
                conn.execute(
                    """INSERT INTO tickets(ticket_pk,ticket_id,ticket_type,status,priority,
                    patient_id,conversation_id,payload_json,idempotency_key,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (ticket_pk, ticket_id, item.ticket_type.value, initial_status,
                     item.priority, item.patient_id, item.conversation_id,
                     self._json(item.payload), item.idempotency_key, now, now),
                )
                conn.execute(
                    """INSERT INTO ticket_events(event_id,ticket_id,event_type,actor_type,
                    from_status,to_status,details_json,created_at)
                    VALUES(?,?,?,?,?,?,?,?)""",
                    (str(uuid.uuid4()), ticket_id, "ticket_created", "system", None,
                     initial_status, self._json(event_details or {}), now),
                )
                notification_payload = dict(notification_payload or {})
                notification_payload["ticket_id"] = ticket_id
                conn.execute(
                    """INSERT INTO notification_outbox(notification_id,ticket_id,recipient,
                    channel,event_type,payload_json,status,created_at,updated_at)
                    VALUES(?,?,?,?,?,?, 'pending',?,?)
                    ON CONFLICT(ticket_id,recipient,event_type) DO NOTHING""",
                    (str(uuid.uuid4()), ticket_id, recipient, "whatsapp",
                     "ticket_created", self._json(notification_payload), now, now),
                )
                row = conn.execute(
                    "SELECT * FROM tickets WHERE ticket_pk=?", (ticket_pk,)
                ).fetchone()
                conn.execute("COMMIT")
                return self._ticket_from_row(row)
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def get_ticket(self, ticket_id: str) -> Optional[Ticket]:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM tickets WHERE ticket_id=? OR ticket_pk=?",
                (ticket_id, ticket_id),
            ).fetchone()
            return self._ticket_from_row(row) if row else None

    def list_ticket_events(self, ticket_id: str) -> List[TicketEvent]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM ticket_events WHERE ticket_id=? ORDER BY created_at,event_id",
                (ticket_id,),
            ).fetchall()
            return [TicketEvent(
                event_id=r["event_id"], ticket_id=r["ticket_id"],
                event_type=r["event_type"], actor_type=r["actor_type"],
                actor_id=r["actor_id"], from_status=r["from_status"],
                to_status=r["to_status"], details=json.loads(r["details_json"]),
                created_at=r["created_at"],
            ) for r in rows]

    def update_ticket_status(
        self, ticket_id: str, new_status: str, actor_type: str,
        actor_id: Optional[str], details: Optional[Dict[str, Any]] = None,
    ) -> Ticket:
        now = utc_now()
        with self._lock:
            conn = self._connection
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT * FROM tickets WHERE ticket_id=?", (ticket_id,)).fetchone()
                if not row:
                    raise KeyError(f"Ticket not found: {ticket_id}")
                old_status = row["status"]
                conn.execute(
                    "UPDATE tickets SET status=?,updated_at=? WHERE ticket_id=?",
                    (new_status, now, ticket_id),
                )
                conn.execute(
                    """INSERT INTO ticket_events(event_id,ticket_id,event_type,actor_type,
                    actor_id,from_status,to_status,details_json,created_at)
                    VALUES(?,?,?,?,?,?,?,?,?)""",
                    (str(uuid.uuid4()), ticket_id, "status_changed", actor_type,
                     actor_id, old_status, new_status, self._json(details or {}), now),
                )
                updated = conn.execute("SELECT * FROM tickets WHERE ticket_id=?", (ticket_id,)).fetchone()
                conn.execute("COMMIT")
                return self._ticket_from_row(updated)
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def update_ticket_payload(
        self, ticket_id: str, payload: Dict[str, Any], actor_type: str,
        actor_id: Optional[str], details: Optional[Dict[str, Any]] = None,
    ) -> Ticket:
        """Update a ticket's coordination details and append an audit event."""
        now = utc_now()
        with self._lock:
            conn = self._connection
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT * FROM tickets WHERE ticket_id=?", (ticket_id,)
                ).fetchone()
                if not row:
                    raise KeyError(f"Ticket not found: {ticket_id}")
                conn.execute(
                    "UPDATE tickets SET payload_json=?,updated_at=? WHERE ticket_id=?",
                    (self._json(payload), now, ticket_id),
                )
                conn.execute(
                    """INSERT INTO ticket_events(event_id,ticket_id,event_type,actor_type,
                    actor_id,from_status,to_status,details_json,created_at)
                    VALUES(?,?,?,?,?,?,?,?,?)""",
                    (str(uuid.uuid4()), ticket_id, "ticket_details_updated", actor_type,
                     actor_id, row["status"], row["status"], self._json(details or {}), now),
                )
                updated = conn.execute(
                    "SELECT * FROM tickets WHERE ticket_id=?", (ticket_id,)
                ).fetchone()
                conn.execute("COMMIT")
                return self._ticket_from_row(updated)
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def register_attachment(self, item: AttachmentInput) -> str:
        now = utc_now()
        with self._lock:
            existing = self._connection.execute(
                "SELECT attachment_id, processing_status, ticket_id FROM attachments WHERE source_message_id=?",
                (item.source_message_id,),
            ).fetchone()
            if existing:
                attachment_id = existing["attachment_id"]
                was_stored = existing["processing_status"] == "stored"
                self._connection.execute(
                    """UPDATE attachments SET ticket_id=COALESCE(?,ticket_id),
                    storage_key=COALESCE(?,storage_key), sha256=COALESCE(?,sha256),
                    processing_status=?, original_filename=?, mime_type=?, size_bytes=?
                    WHERE attachment_id=?""",
                    (item.ticket_id, item.storage_key, item.sha256, item.processing_status,
                     item.original_filename, item.mime_type, item.size_bytes, attachment_id),
                )
                if item.ticket_id and item.processing_status == "stored" and not was_stored:
                    self._connection.execute(
                        """INSERT INTO ticket_events(event_id,ticket_id,event_type,actor_type,
                        from_status,to_status,details_json,created_at)
                        VALUES(?,?,?,?,?,?,?,?)""",
                        (str(uuid.uuid4()), item.ticket_id, "attachment_stored", "system",
                         None, None, self._json({"attachment_id": attachment_id,
                         "filename": item.original_filename}), now),
                    )
                return attachment_id

            attachment_id = str(uuid.uuid4())
            self._connection.execute(
                """INSERT INTO attachments(attachment_id,patient_id,conversation_id,ticket_id,
                source_channel,source_message_id,original_filename,mime_type,size_bytes,
                storage_key,sha256,processing_status,received_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (attachment_id, item.patient_id, item.conversation_id, item.ticket_id,
                 item.source_channel, item.source_message_id, item.original_filename,
                 item.mime_type, item.size_bytes, item.storage_key, item.sha256,
                 item.processing_status, now),
            )
            if item.ticket_id and item.processing_status == "stored":
                self._connection.execute(
                    """INSERT INTO ticket_events(event_id,ticket_id,event_type,actor_type,
                    from_status,to_status,details_json,created_at)
                    VALUES(?,?,?,?,?,?,?,?)""",
                    (str(uuid.uuid4()), item.ticket_id, "attachment_stored", "system",
                     None, None, self._json({"attachment_id": attachment_id,
                     "filename": item.original_filename}), now),
                )
            return attachment_id

    def list_attachments(self, ticket_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM attachments WHERE ticket_id=? ORDER BY received_at",
                (ticket_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def enqueue_notification(
        self, ticket_id: str, recipient: str, event_type: str,
        payload: Dict[str, Any], channel: str = "whatsapp",
    ) -> None:
        now = utc_now()
        with self._lock:
            self._connection.execute(
                """INSERT INTO notification_outbox(notification_id,ticket_id,recipient,
                channel,event_type,payload_json,status,created_at,updated_at)
                VALUES(?,?,?,?,?,?, 'pending',?,?)
                ON CONFLICT(ticket_id,recipient,event_type) DO NOTHING""",
                (str(uuid.uuid4()), ticket_id, recipient, channel, event_type,
                 self._json(payload), now, now),
            )

    def list_pending_notifications(self, limit: int = 50) -> List[NotificationOutboxItem]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM notification_outbox WHERE status IN ('pending','failed') "
                "ORDER BY created_at LIMIT ?", (limit,),
            ).fetchall()
            return [NotificationOutboxItem(
                notification_id=r["notification_id"], ticket_id=r["ticket_id"],
                recipient=r["recipient"], channel=r["channel"], event_type=r["event_type"],
                payload=json.loads(r["payload_json"]), status=r["status"],
                attempts=r["attempts"], provider_message_id=r["provider_message_id"],
                last_error=r["last_error"], created_at=r["created_at"], updated_at=r["updated_at"],
            ) for r in rows]

    def mark_notification_submitted(self, notification_id: str, provider_message_id: str) -> None:
        with self._lock:
            self._connection.execute(
                """UPDATE notification_outbox SET status='submitted',attempts=attempts+1,
                provider_message_id=?,last_error=NULL,updated_at=? WHERE notification_id=?""",
                (provider_message_id, utc_now(), notification_id),
            )

    def mark_notification_failed(self, notification_id: str, error: str) -> None:
        with self._lock:
            self._connection.execute(
                """UPDATE notification_outbox SET status='failed',attempts=attempts+1,
                last_error=?,updated_at=? WHERE notification_id=?""",
                (error[:1000], utc_now(), notification_id),
            )
