import pytest
from coordination.config import normalize_e164
from coordination.coordinator_updates import is_authorized_coordinator, parse_coordinator_update
from coordination.storage import LocalFileStorage


def test_default_coordinator_number_is_normalized():
    assert normalize_e164("+90 535 259 17 65") == "+905352591765"


def test_rejects_phone_without_country_code():
    with pytest.raises(ValueError):
        normalize_e164("05352591765")


def test_coordinator_update_parser():
    update = parse_coordinator_update(
        "Ticket: TW-APT-20261122-00001\nSTATUS: CONFIRMED\nDATE: 2026-12-05\nTIME: 14:30\nNOTE: Confirmed with neurosurgery."
    )
    assert update.ticket_id == "TW-APT-20261122-00001"
    assert update.status == "confirmed"
    assert update.date == "2026-12-05"
    assert update.time == "14:30"


def test_coordinator_sender_allowlist():
    assert is_authorized_coordinator("+90 535 259 17 65", ["+905352591765"])
    assert not is_authorized_coordinator("+905551112233", ["+905352591765"])


def test_local_storage_round_trip_and_hash(tmp_path):
    storage = LocalFileStorage(str(tmp_path / "private"))
    result = storage.put("patient-1/report.pdf", b"example-pdf-content")
    assert result.size_bytes == len(b"example-pdf-content")
    assert len(result.sha256) == 64
    assert storage.get("patient-1/report.pdf") == b"example-pdf-content"


def test_local_storage_rejects_path_traversal(tmp_path):
    storage = LocalFileStorage(str(tmp_path / "private"))
    with pytest.raises(ValueError):
        storage.put("../outside.txt", b"no")
