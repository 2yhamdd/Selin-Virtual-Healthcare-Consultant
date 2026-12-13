# Selin Phase 4 — Persistent Patient Records and Conversations

## What this update changes

This is an additive extension of the Phase 2 coordination package and Phase 3
conversation graph. It does not replace `graph.py`, `state.py`, `safety.py`,
`workflow.py`, `extraction.py`, or the ticket workflow.

### Included

- Stable channel identity mapping: one patient per stable identity within a
  channel, without guessing that two different channels belong to the same person.
- Persistent, ordered conversation messages with idempotency by message ID.
- Persistent LangGraph state snapshots, restored before each new turn.
- A patient-level longitudinal record for patient-reported medical history,
  diagnosis history, medications, allergies, treatments and investigations.
- Field-name-only audit events for patient-record changes.
- An additive migration for existing SQLite databases.
- Minimum-necessary coordinator notifications: ticket reference, category and
  required action only. Patient name, phone number and clinical summary are not
  included in notification payloads or rendered messages.
- Updated terminal `chat.py` using the persistent conversation manager.

### Files replaced or added

Replace these complete files:

- `chat.py`
- `coordination/__init__.py`
- `coordination/graph_bridge.py`
- `coordination/notifications.py`
- `coordination/postgres_schema.sql`
- `coordination/README.md`
- `coordination/repository.py`
- `coordination/service.py`

Add these new files:

- `coordination/persistence.py`
- `tests_coordination/test_persistent_records.py`

Keep every other existing project file, especially `coordination/workflow.py`,
`graph.py`, `state.py`, `safety.py`, `.env`, and your existing tests.
`agent.py` and `database.py` remain untouched; they can stay empty for now.

## Installation

From the project root, back up the files being replaced and your current local
database if it exists:

```bash
mkdir -p backups/phase4_before/coordination
cp chat.py backups/phase4_before/ 2>/dev/null || true
cp coordination/__init__.py coordination/graph_bridge.py coordination/notifications.py \
   coordination/postgres_schema.sql coordination/README.md \
   coordination/repository.py coordination/service.py \
   backups/phase4_before/coordination/
if [ -f data/selin_coordination.sqlite3 ]; then
  cp data/selin_coordination.sqlite3 backups/phase4_before/
fi
```

Move the downloaded ZIP to your project root, then extract it:

```bash
unzip -o ~/Downloads/selin_phase4_persistent_records.zip
```

The database migration is additive: it creates the new tables and adds
`conversations.state_json` when missing. It does not intentionally delete
existing patient or ticket records. Keep the backup regardless.

## Test

First run the coordination suite:

```bash
pytest -q tests_coordination
```

Then run the application and coordination regression suites:

```bash
pytest -q tests tests_coordination
```

The two persistent LangGraph integration tests require `langchain-core` and
will run in the project's configured virtual environment. They are skipped in
minimal environments where LangChain is unavailable.

## Test the terminal conversation persistence

```bash
python chat.py
```

Send a short test message, type `/exit`, then run `python chat.py` again. The
same local terminal identity and `terminal-main` conversation are reused. Selin
should have the previous conversation history available. Type `/new` to create
a separate conversation for the same local test identity.

For a separate local test persona, set a different identity before launching:

```bash
SELIN_TERMINAL_USER_ID=local-test-patient-02 python chat.py
```

The terminal adapter is for development only. Real website and WhatsApp
adapters must supply stable, verified user IDs and conversation IDs. For
webhook retries, pass the provider's stable inbound message ID as
`external_message_id` to `PersistentConversationManager.process_turn`.

## Important limitations

- The local SQLite database contains sensitive patient and conversation data.
  It is not encrypted by this phase. Do not use real patient records or expose
  the database through a public web server.
- This is not production deployment. Encryption/key management, role-based
  access, consent enforcement, retention/deletion, backup policy, security
  review and KVKK/legal review remain required.
- The PostgreSQL schema is a migration blueprint only. No Supabase/PostgreSQL
  connection is activated.
- WhatsApp Cloud API, media download, webhook verification and delivery are not
  activated by this phase.
- Patient medical history is patient-reported, not clinician-verified.
- Cross-channel patient linking is intentionally not automatic. A verified
  patient-controlled linking process must be built before merging web and
  WhatsApp identities.
- The terminal identity defaults to one local test patient. Use a different
  `SELIN_TERMINAL_USER_ID` when testing a different persona.
