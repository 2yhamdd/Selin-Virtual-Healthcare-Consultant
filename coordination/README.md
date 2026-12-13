# Selin Coordination and Persistence

This package provides the local SQLite persistence foundation for Selin. The
SQLite database is the source of truth for patient identities, conversations,
messages, longitudinal patient-reported medical history, tickets, attachment
metadata, ticket events and notification outbox records.

## Phase 4 additions

- Stable external identities scoped by channel (`channel` + `external_user_id`).
- Conversation state snapshots stored in `conversations.state_json`.
- Ordered, idempotent messages stored in `conversation_messages`; channel adapters
  can pass the provider's external message ID to suppress duplicate webhook turns.
- Longitudinal patient-reported history in `patient_medical_records`.
- `patient_record_events` audits changed field names without copying clinical
  values into the audit event.
- `PersistentConversationManager` restores saved state and full message history
  before invoking LangGraph, then persists the result.
- Existing SQLite databases receive an additive `state_json` migration.
- Coordinator notification payloads contain only a ticket reference, ticket
  category and action instruction. Patient identity and clinical details stay
  in the protected coordination database.

## Identity rules

A channel adapter must supply a stable `external_user_id`:

- WhatsApp: verified sender phone number from the webhook.
- Website: authenticated user ID or securely issued persistent session ID.
- Local terminal: stable local test identity.

Do not use a display name as an identity key. Do not automatically merge web,
WhatsApp or email identities based only on a matching name or unverified email.
Cross-channel linking requires a verified patient-controlled process.

## Persistent conversation use

```python
from langchain_core.messages import HumanMessage
from coordination import (
    PersistentConversationManager,
    SQLiteCoordinationRepository,
)
from graph import agent

repository = SQLiteCoordinationRepository("./data/selin_coordination.sqlite3")
manager = PersistentConversationManager(repository, agent)

turn = manager.process_turn(
    channel="web",
    external_user_id="stable-authenticated-user-id",
    external_thread_id="stable-conversation-id",
    message=HumanMessage(content="I need help with my treatment"),
    external_message_id="provider-message-id-123",
    initial_state={"channel": "web"},
)
print(turn["state"]["messages"][-1].content)
```

The `external_user_id` and `external_thread_id` must be stable and supplied by
the channel adapter. The manager restores the saved snapshot and ordered
messages from SQLite and uses a fresh internal LangGraph invocation ID for each
turn. The default in-memory checkpointer is not treated as durable storage.

## Longitudinal medical record

The patient-level record currently stores only these patient-reported fields:

- Previous diagnosis and diagnosis status
- Medical history
- Current medications
- Allergies
- Previous treatments
- Previous investigations

These values are not clinician-verified. They must not be presented as a
confirmed diagnosis or medical assessment. Conversation-specific symptoms,
appointments, emergency state and intake progress remain in the conversation
snapshot and ticket records, not in a permanent patient profile by default.

## Existing coordination features

Appointment, medical-review, human-intervention and emergency tickets remain
supported, including ticket events, attachment metadata, local private file
storage and the notification outbox. Meta WhatsApp delivery is not connected.
An outbox item does not mean a notification was sent or delivered.

Coordinator notifications are intentionally minimal: ticket reference,
category and required action. Staff must open the authenticated coordination
system to view patient identity and clinical information.

## Local database

Default path:

```env
SELIN_COORDINATION_DB_PATH=./data/selin_coordination.sqlite3
```

Keep `data/`, `private_uploads/` and `.env` out of version control. The SQLite
file contains sensitive patient information and must not be exposed through a
web server or committed to Git.

## Tests

```bash
pytest -q tests_coordination
```

The persistent LangGraph manager integration test requires `langchain-core`;
it is skipped in minimal environments where that dependency is unavailable.

## Production requirements — not completed by this phase

Before real patient use, implement a production PostgreSQL repository and
migrations, private object storage, encryption and key management, authenticated
role-based access, webhook signature verification, consent enforcement, access
logging, backups, retention/deletion policies and a reviewed KVKK/data-processing
framework. The PostgreSQL schema is a migration blueprint, not an active
connection. WhatsApp Cloud API is not connected by this package.
