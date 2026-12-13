import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from coordination import ConversationInput, PatientInput, SQLiteCoordinationRepository, TicketService
from coordination.config import CoordinationSettings


@pytest.fixture
def setup_services(tmp_path):
    db_path = str(tmp_path / "selin-test.sqlite3")
    repo = SQLiteCoordinationRepository(db_path)
    settings = CoordinationSettings(
        coordinator_whatsapp_number="+905352591765",
        database_path=db_path,
        notification_enabled=False,
    )
    service = TicketService(repo, settings)
    patient_id = repo.upsert_patient(PatientInput(
        name="Ahmed", age=45, country="Libya",
        whatsapp_number="+218912345678", preferred_language="en",
    ))
    conversation_id = repo.get_or_create_conversation(
        patient_id,
        ConversationInput(channel="whatsapp", external_thread_id="wamid-test-conversation"),
    )
    yield repo, service, patient_id, conversation_id
    repo.close()
