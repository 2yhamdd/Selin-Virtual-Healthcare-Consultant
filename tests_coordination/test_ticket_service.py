from coordination import AttachmentInput, TicketStatus
from coordination.notifications import NotificationDispatcher


class FakeAdapter:
    def __init__(self):
        self.sent = []

    def send_text(self, recipient, text):
        self.sent.append((recipient, text))
        return "wamid-provider-accepted-123"


def test_appointment_ticket_and_outbox_created_atomically(setup_services):
    repo, service, patient_id, conversation_id = setup_services
    ticket = service.create_appointment_request(
        patient_id, conversation_id,
        {"specialty": "Neurosurgery", "hospital": "Medipol",
         "preferred_doctor": "Senior specialist", "preferred_date": "Earliest available",
         "case_summary": "Patient-reported herniated disc; MRI available."},
        idempotency_key="conv-1:appointment-1",
    )
    assert ticket.ticket_id.startswith("TW-APT-")
    assert ticket.status == "submitted"
    pending = repo.list_pending_notifications()
    assert len(pending) == 1
    assert pending[0].recipient == "+905352591765"
    assert pending[0].payload["ticket_id"] == ticket.ticket_id
    assert pending[0].payload["ticket_type"] == "appointment_request"

    # Notifications must contain only the minimum information needed to route
    # the coordinator to the secure system, never patient or clinical details.
    assert set(pending[0].payload) == {"ticket_id", "ticket_type", "action_required"}
    for sensitive_key in (
        "patient_name", "patient_phone", "phone", "specialty", "hospital",
        "preferred_doctor", "case_summary", "medical_history",
    ):
        assert sensitive_key not in pending[0].payload


def test_ticket_creation_is_idempotent(setup_services):
    repo, service, patient_id, conversation_id = setup_services
    kwargs = dict(patient_id=patient_id, conversation_id=conversation_id,
                  payload={"specialty": "Urology"}, idempotency_key="same-idempotency-key")
    first = service.create_appointment_request(**kwargs)
    second = service.create_appointment_request(**kwargs)
    assert first.ticket_id == second.ticket_id
    assert len(repo.list_ticket_events(first.ticket_id)) == 1
    assert len(repo.list_pending_notifications()) == 1


def test_medical_review_waits_for_documents_then_updates(setup_services):
    repo, service, patient_id, conversation_id = setup_services
    ticket = service.create_medical_review_request(
        patient_id, conversation_id,
        {"specialty": "Oncology", "case_summary": "Patient requests second opinion."},
        idempotency_key="conv-2:medical-review-1",
    )
    assert ticket.status == "awaiting_documents"
    attachment_id = service.register_received_attachment(AttachmentInput(
        patient_id=patient_id, conversation_id=conversation_id,
        source_channel="whatsapp", source_message_id="wamid-media-001",
        original_filename="biopsy-report.pdf", mime_type="application/pdf",
        size_bytes=120_000, storage_key="patients/test/biopsy-report.pdf",
        sha256="abc123", ticket_id=ticket.ticket_id, processing_status="stored",
    ))
    updated = service.get_ticket(ticket.ticket_id)
    assert attachment_id
    assert updated.status == "documents_received"
    assert len(repo.list_attachments(ticket.ticket_id)) == 1
    assert len(repo.list_pending_notifications()) == 2


def test_attachment_registration_is_idempotent(setup_services):
    repo, service, patient_id, conversation_id = setup_services
    ticket = service.create_medical_review_request(patient_id, conversation_id, {}, "conv-3:review")
    attachment = AttachmentInput(
        patient_id=patient_id, conversation_id=conversation_id,
        source_channel="whatsapp", source_message_id="wamid-media-repeat",
        original_filename="scan.pdf", mime_type="application/pdf", size_bytes=100,
        storage_key="patients/test/scan.pdf", ticket_id=ticket.ticket_id,
        processing_status="stored",
    )
    first = service.register_received_attachment(attachment)
    second = service.register_received_attachment(attachment)
    assert first == second
    assert len(repo.list_attachments(ticket.ticket_id)) == 1


def test_only_valid_status_transitions_are_allowed(setup_services):
    _, service, patient_id, conversation_id = setup_services
    ticket = service.create_appointment_request(patient_id, conversation_id, {}, "conv-4:appointment")
    updated = service.update_status(ticket.ticket_id, TicketStatus.UNDER_REVIEW.value,
                                    actor_type="coordinator", actor_id="coord-1")
    assert updated.status == "under_review"
    try:
        service.update_status(ticket.ticket_id, TicketStatus.RESPONSE_AVAILABLE.value,
                              actor_type="coordinator", actor_id="coord-1")
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid status transition should be rejected")


def test_notification_stays_pending_until_adapter_exists(setup_services):
    repo, service, patient_id, conversation_id = setup_services
    service.create_appointment_request(patient_id, conversation_id,
                                        {"specialty": "Cardiology"}, "conv-5:appointment")
    result = NotificationDispatcher(repo).dispatch_pending()
    assert result["submitted"] == 0
    assert result["pending"] == 1
    assert "outbox items remain pending" in result["message"]


def test_notification_adapter_submission_is_recorded(setup_services):
    repo, service, patient_id, conversation_id = setup_services
    service.create_appointment_request(patient_id, conversation_id,
                                        {"specialty": "Cardiology"}, "conv-6:appointment")
    adapter = FakeAdapter()
    result = NotificationDispatcher(repo, adapter, enabled=True).dispatch_pending()
    assert result == {"submitted": 1, "failed": 0}
    assert adapter.sent[0][0] == "+905352591765"
    assert "TIPWAY | COORDINATION ALERT" in adapter.sent[0][1]
    assert "Patient details are available only in the secure coordination system." in adapter.sent[0][1]
    assert repo.list_pending_notifications() == []


def test_emergency_escalation_is_a_separate_critical_ticket(setup_services):
    repo, service, patient_id, conversation_id = setup_services
    ticket = service.create_emergency_escalation(
        patient_id, conversation_id,
        {"case_summary": "Patient reported chest pressure and shortness of breath."},
        idempotency_key="conv-emergency-1",
    )
    assert ticket.ticket_type == "emergency_escalation"
    assert ticket.priority == "critical"
    notification = repo.list_pending_notifications()[0]
    assert "URGENT" in notification.payload["action_required"]


def test_attachment_can_be_retried_after_initial_download_failure(setup_services):
    repo, service, patient_id, conversation_id = setup_services
    ticket = service.create_medical_review_request(
        patient_id, conversation_id, {}, "conv-retry:review",
    )
    initial = AttachmentInput(
        patient_id=patient_id, conversation_id=conversation_id,
        source_channel="whatsapp", source_message_id="wamid-retry-media",
        original_filename="pathology.pdf", mime_type="application/pdf", size_bytes=500,
        ticket_id=ticket.ticket_id, processing_status="download_failed",
    )
    attachment_id = service.register_received_attachment(initial)
    retry = AttachmentInput(
        patient_id=patient_id, conversation_id=conversation_id,
        source_channel="whatsapp", source_message_id="wamid-retry-media",
        original_filename="pathology.pdf", mime_type="application/pdf", size_bytes=500,
        storage_key="patients/p1/pathology.pdf", sha256="f" * 64,
        ticket_id=ticket.ticket_id, processing_status="stored",
    )
    assert service.register_received_attachment(retry) == attachment_id
    stored = repo.list_attachments(ticket.ticket_id)[0]
    assert stored["processing_status"] == "stored"
    assert stored["storage_key"] == "patients/p1/pathology.pdf"


def test_notifications_are_disabled_by_default_even_if_adapter_is_present(setup_services):
    repo, service, patient_id, conversation_id = setup_services
    service.create_appointment_request(patient_id, conversation_id, {}, "conv-7:appointment")
    adapter = FakeAdapter()
    result = NotificationDispatcher(repo, adapter, enabled=False).dispatch_pending()
    assert result["submitted"] == 0
    assert adapter.sent == []
    assert len(repo.list_pending_notifications()) == 1
