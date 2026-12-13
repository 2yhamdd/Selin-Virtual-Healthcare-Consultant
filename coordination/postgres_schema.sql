-- PostgreSQL/Supabase target schema for the production repository adapter.
-- This is a migration blueprint; the current runnable repository is SQLite.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS patients (
    patient_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT,
    age INTEGER CHECK (age IS NULL OR age BETWEEN 0 AND 120),
    country TEXT,
    city TEXT,
    whatsapp_number TEXT UNIQUE,
    email TEXT,
    preferred_language TEXT,
    profile_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS conversations (
    conversation_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id UUID NOT NULL REFERENCES patients(patient_id),
    channel TEXT NOT NULL,
    external_thread_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    state_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(channel, external_thread_id)
);

CREATE TABLE IF NOT EXISTS external_identities (
    identity_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    channel TEXT NOT NULL,
    external_user_id TEXT NOT NULL,
    patient_id UUID NOT NULL REFERENCES patients(patient_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(channel, external_user_id)
);
CREATE INDEX IF NOT EXISTS idx_external_identity_patient ON external_identities(patient_id);

CREATE TABLE IF NOT EXISTS conversation_messages (
    row_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id UUID NOT NULL REFERENCES conversations(conversation_id),
    message_id TEXT NOT NULL,
    message_type TEXT NOT NULL,
    message_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(conversation_id, message_id)
);
CREATE INDEX IF NOT EXISTS idx_conversation_messages_order
    ON conversation_messages(conversation_id, row_id);

CREATE TABLE IF NOT EXISTS patient_medical_records (
    patient_id UUID PRIMARY KEY REFERENCES patients(patient_id),
    record_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    version INTEGER NOT NULL DEFAULT 1,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS patient_record_events (
    event_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id UUID NOT NULL REFERENCES patients(patient_id),
    event_type TEXT NOT NULL,
    actor_type TEXT NOT NULL,
    actor_id TEXT,
    changed_fields_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_patient_record_events_patient
    ON patient_record_events(patient_id, created_at);

CREATE TABLE IF NOT EXISTS tickets (
    ticket_pk UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id TEXT NOT NULL UNIQUE,
    ticket_type TEXT NOT NULL CHECK (ticket_type IN (
        'appointment_request', 'medical_review', 'human_intervention', 'emergency_escalation'
    )),
    status TEXT NOT NULL,
    priority TEXT NOT NULL DEFAULT 'normal',
    patient_id UUID NOT NULL REFERENCES patients(patient_id),
    conversation_id UUID NOT NULL REFERENCES conversations(conversation_id),
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    idempotency_key TEXT NOT NULL UNIQUE,
    assigned_coordinator TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_tickets_patient_created ON tickets(patient_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tickets_status_created ON tickets(status, created_at DESC);

CREATE TABLE IF NOT EXISTS ticket_events (
    event_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id TEXT NOT NULL REFERENCES tickets(ticket_id),
    event_type TEXT NOT NULL,
    actor_type TEXT NOT NULL,
    actor_id TEXT,
    from_status TEXT,
    to_status TEXT,
    details_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_ticket_events_ticket_created ON ticket_events(ticket_id, created_at);

CREATE TABLE IF NOT EXISTS attachments (
    attachment_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id UUID NOT NULL REFERENCES patients(patient_id),
    conversation_id UUID NOT NULL REFERENCES conversations(conversation_id),
    ticket_id TEXT REFERENCES tickets(ticket_id),
    source_channel TEXT NOT NULL,
    source_message_id TEXT NOT NULL UNIQUE,
    original_filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size_bytes BIGINT NOT NULL CHECK (size_bytes >= 0),
    storage_key TEXT,
    sha256 TEXT,
    processing_status TEXT NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_attachments_ticket ON attachments(ticket_id, received_at);

CREATE TABLE IF NOT EXISTS notification_outbox (
    notification_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id TEXT NOT NULL REFERENCES tickets(ticket_id),
    recipient TEXT NOT NULL,
    channel TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    provider_message_id TEXT,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(ticket_id, recipient, event_type)
);
CREATE INDEX IF NOT EXISTS idx_notification_outbox_status_created
    ON notification_outbox(status, created_at);

CREATE TABLE IF NOT EXISTS ticket_counters (
    counter_key TEXT PRIMARY KEY,
    value BIGINT NOT NULL
);

-- Production security notes:
-- 1. Enable RLS on all patient-related tables.
-- 2. Do not expose service-role credentials to client applications.
-- 3. Restrict coordinator access by authenticated user/role.
-- 4. Store files in a private bucket; database rows hold storage keys only.
-- 5. Define retention, deletion, backup and audit policies before live patient use.
-- 6. Verify channel identities before linking multiple channels to one patient.
-- 7. Message and medical-record tables contain sensitive health information.
