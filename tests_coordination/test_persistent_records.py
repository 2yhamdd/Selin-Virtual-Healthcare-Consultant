import json
import sqlite3

import pytest

from coordination.models import ConversationInput, PatientInput
from coordination.repository import SQLiteCoordinationRepository


def test_external_identity_reuses_patient_and_keeps_channels_separate(tmp_path):
    repo = SQLiteCoordinationRepository(str(tmp_path / "records.sqlite3"))
    first = repo.get_or_create_patient_for_identity("web", "user-123", PatientInput(name="Aya"))
    second = repo.get_or_create_patient_for_identity("web", "user-123", PatientInput(age=34))
    third = repo.get_or_create_patient_for_identity(
        "whatsapp", "+218911234567", PatientInput(name="Aya", whatsapp_number="+218911234567")
    )
    assert first == second
    assert third != first
    patient = repo.get_patient(first)
    assert patient["name"] == "Aya"
    assert patient["age"] == 34
    repo.close()


def test_messages_are_ordered_and_idempotent(tmp_path):
    repo = SQLiteCoordinationRepository(str(tmp_path / "records.sqlite3"))
    patient_id = repo.upsert_patient(PatientInput(name="Ahmed"))
    conversation_id = repo.get_or_create_conversation(
        patient_id, ConversationInput(channel="web", external_thread_id="thread-1")
    )
    payload = {"type": "human", "data": {"content": "Hello"}}
    assert repo.append_message(conversation_id, "m1", "human", payload)
    assert not repo.append_message(conversation_id, "m1", "human", payload)
    repo.append_message(conversation_id, "m2", "ai", {"type": "ai", "data": {"content": "Hi"}})
    assert [row["message_id"] for row in repo.list_messages(conversation_id)] == ["m1", "m2"]
    repo.close()


def test_conversation_state_survives_repository_restart(tmp_path):
    path = str(tmp_path / "records.sqlite3")
    repo = SQLiteCoordinationRepository(path)
    patient_id = repo.upsert_patient(PatientInput(name="Mariam"))
    conversation_id = repo.get_or_create_conversation(
        patient_id, ConversationInput(channel="web", external_thread_id="thread-2")
    )
    repo.save_conversation_state(conversation_id, {"patient_name": "Mariam", "age": 42})
    repo.close()
    reopened = SQLiteCoordinationRepository(path)
    assert reopened.load_conversation_state(conversation_id) == {"patient_name": "Mariam", "age": 42}
    reopened.close()


def test_patient_medical_record_merges_and_audits_field_names_only(tmp_path):
    repo = SQLiteCoordinationRepository(str(tmp_path / "records.sqlite3"))
    patient_id = repo.upsert_patient(PatientInput(name="Omar"))
    repo.save_patient_medical_record(
        patient_id,
        {"allergies": "Penicillin", "medical_history": "Hypertension", "unsupported": "ignored"},
    )
    repo.save_patient_medical_record(patient_id, {"current_medications": "Medication A"})
    assert repo.get_patient_medical_record(patient_id) == {
        "allergies": "Penicillin", "medical_history": "Hypertension",
        "current_medications": "Medication A",
    }
    events = repo.list_patient_record_events(patient_id)
    assert len(events) == 2
    assert "Penicillin" not in json.dumps(events)
    assert events[0]["changed_fields"] == ["allergies", "medical_history"]
    repo.close()


def test_old_conversations_table_gets_additive_state_migration(tmp_path):
    path = str(tmp_path / "legacy.sqlite3")
    connection = sqlite3.connect(path)
    connection.executescript("""
        CREATE TABLE patients (patient_id TEXT PRIMARY KEY, name TEXT, age INTEGER,
        country TEXT, city TEXT, whatsapp_number TEXT UNIQUE, email TEXT,
        preferred_language TEXT, profile_json TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE conversations (conversation_id TEXT PRIMARY KEY,
        patient_id TEXT NOT NULL, channel TEXT NOT NULL, external_thread_id TEXT NOT NULL,
        status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        UNIQUE(channel, external_thread_id));
    """)
    connection.close()
    repo = SQLiteCoordinationRepository(path)
    columns = {row["name"] for row in repo._connection.execute("PRAGMA table_info(conversations)")}
    assert "state_json" in columns
    repo.close()


def test_whatsapp_external_identity_uses_verified_sender_not_extracted_contact(tmp_path):
    from coordination.graph_bridge import ensure_patient_and_conversation
    repo = SQLiteCoordinationRepository(str(tmp_path / "identity.sqlite3"))
    patient_id, _ = ensure_patient_and_conversation(
        repo,
        {"channel": "whatsapp", "contact": "+218900000000", "patient_name": "Patient"},
        "wa-thread-1",
        external_user_id="+218911111111",
    )
    assert repo.get_patient(patient_id)["whatsapp_number"] == "+218911111111"
    repo.close()


def test_manager_restores_history_after_database_reopen(tmp_path):
    pytest.importorskip("langchain_core")
    from langchain_core.messages import AIMessage, HumanMessage
    from coordination.persistence import PersistentConversationManager

    class FakeGraph:
        def invoke(self, state, config):
            assert config["configurable"]["thread_id"]
            messages = list(state["messages"])
            messages.append(AIMessage(content=f"Reply {len(messages)}"))
            return {**state, "messages": messages, "intake_stage": "persisted"}

    path = str(tmp_path / "chat.sqlite3")
    repo = SQLiteCoordinationRepository(path)
    manager = PersistentConversationManager(repo, FakeGraph())
    first = manager.process_turn(
        channel="web", external_user_id="web-user-1", external_thread_id="thread-1",
        message=HumanMessage(content="Hello"), initial_state={"channel": "web"},
    )
    repo.close()

    reopened = SQLiteCoordinationRepository(path)
    manager = PersistentConversationManager(reopened, FakeGraph())
    second = manager.process_turn(
        channel="web", external_user_id="web-user-1", external_thread_id="thread-1",
        message=HumanMessage(content="My name is Aya"), initial_state={"channel": "web"},
    )
    assert second["patient_id"] == first["patient_id"]
    assert second["conversation_id"] == first["conversation_id"]
    history = manager.get_history(first["conversation_id"])
    assert [row["message_type"] for row in history] == ["human", "ai", "human", "ai"]
    assert reopened.load_conversation_state(first["conversation_id"])["intake_stage"] == "persisted"
    reopened.close()


def test_same_external_thread_cannot_be_claimed_by_another_identity(tmp_path):
    from coordination.graph_bridge import ensure_patient_and_conversation
    repo = SQLiteCoordinationRepository(str(tmp_path / "thread-owner.sqlite3"))
    ensure_patient_and_conversation(
        repo, {"channel": "web"}, "shared-thread", external_user_id="user-one"
    )
    with pytest.raises(ValueError, match="different channel identity"):
        ensure_patient_and_conversation(
            repo, {"channel": "web"}, "shared-thread", external_user_id="user-two"
        )
    repo.close()


def test_duplicate_provider_message_id_does_not_create_second_reply(tmp_path):
    pytest.importorskip("langchain_core")
    from langchain_core.messages import AIMessage, HumanMessage
    from coordination.persistence import PersistentConversationManager

    class CountingGraph:
        calls = 0
        def invoke(self, state, config):
            self.calls += 1
            return {**state, "messages": list(state["messages"]) + [AIMessage(content="One reply")]}

    repo = SQLiteCoordinationRepository(str(tmp_path / "dedupe.sqlite3"))
    graph = CountingGraph()
    manager = PersistentConversationManager(repo, graph)
    kwargs = dict(
        channel="whatsapp", external_user_id="+218911111111",
        external_thread_id="wa-thread", external_message_id="wamid-unique-1",
        message=HumanMessage(content="Hello"), initial_state={"channel": "whatsapp"},
    )
    first = manager.process_turn(**kwargs)
    second = manager.process_turn(**kwargs)
    assert graph.calls == 1
    assert first["conversation_id"] == second["conversation_id"]
    assert second["duplicate"] is True
    assert len(manager.get_history(first["conversation_id"])) == 2
    repo.close()
