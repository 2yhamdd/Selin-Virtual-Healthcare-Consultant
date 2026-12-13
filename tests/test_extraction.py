"""Tests for Selin's patient-information extraction.

These tests are offline. They use an injected extractor so they do not call
OpenAI or require API credentials.
"""

import pytest

pytest.importorskip("langchain_core")

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from extraction import (
    EXTRACTION_INSTRUCTIONS,
    MAX_PATIENT_MESSAGES,
    DocumentMention,
    PatientDetails,
    _get_patient_messages,
    extract_patient_details,
)


def test_contextual_question_and_short_patient_answer_are_both_passed_to_extractor():
    """The extractor must receive the question that gives a short answer meaning."""

    messages = [
        HumanMessage(content="I have Parkinson's disease."),
        AIMessage(
            content=(
                "Do you experience stiffness, slow movement, "
                "or balance problems?"
            )
        ),
        HumanMessage(content="Yes, all of them."),
    ]

    captured_payload = []

    def fake_extractor(payload):
        captured_payload.extend(payload)

        # This fake models only the context-availability requirement:
        # it returns the symptoms if both sides of the exchange are present.
        conversation_text = "\n".join(
            str(message.content) for message in payload
        )
        assert "stiffness" in conversation_text
        assert "Yes, all of them." in conversation_text

        return {"associated_symptoms": "stiffness, slow movement, balance problems"}

    result = extract_patient_details(messages, extractor=fake_extractor)

    assert result["associated_symptoms"] == (
        "stiffness, slow movement, balance problems"
    )
    assert any(
        isinstance(message, AIMessage)
        and "stiffness" in message.content
        for message in captured_payload
    )
    assert any(
        isinstance(message, HumanMessage)
        and message.content == "Yes, all of them."
        for message in captured_payload
    )


def test_assistant_messages_are_context_not_evidence_of_patient_facts():
    """The extraction prompt must explicitly restrict how assistant text is used."""

    prompt = EXTRACTION_INSTRUCTIONS.lower()

    assert "assistant messages" in prompt
    assert "context only" in prompt
    assert "never evidence of patient facts" in prompt
    assert "patient explicitly confirms" in prompt


def test_message_selection_keeps_human_and_assistant_messages_in_order():
    messages = [
        HumanMessage(content="Patient statement"),
        AIMessage(content="Assistant question"),
        HumanMessage(content="Patient answer"),
    ]

    selected = _get_patient_messages(messages)

    assert selected == messages


def test_message_selection_limits_history_to_latest_maximum():
    messages = []
    for index in range(MAX_PATIENT_MESSAGES // 2 + 1):
        messages.append(HumanMessage(content=f"patient-{index}"))
        messages.append(AIMessage(content=f"assistant-{index}"))

    selected = _get_patient_messages(messages)

    assert len(selected) == MAX_PATIENT_MESSAGES
    assert selected[0].content == "patient-1"
    assert selected[-1].content == f"assistant-{MAX_PATIENT_MESSAGES // 2}"


def test_empty_or_non_conversation_input_returns_empty_without_calling_extractor():
    called = False

    def fake_extractor(_payload):
        nonlocal called
        called = True
        return {"patient_name": "Should not be returned"}

    result = extract_patient_details(
        [SystemMessage(content="Not a patient or assistant turn")],
        extractor=fake_extractor,
    )

    assert result == {}
    assert called is False


def test_none_and_empty_values_are_removed_from_extraction_result():
    def fake_extractor(_payload):
        return {
            "patient_name": "  Aya  ",
            "age": None,
            "symptoms": " ",
            "specialty_details": {
                "tumor_size": "3.5 cm",
                "tumor_side": None,
                "empty_list": [],
            },
            "documents": [
                {
                    "document_type": "MRI",
                    "availability": "available",
                    "notes": None,
                }
            ],
        }

    result = extract_patient_details(
        [HumanMessage(content="My name is Aya.")],
        extractor=fake_extractor,
    )

    assert result == {
        "patient_name": "Aya",
        "specialty_details": {"tumor_size": "3.5 cm"},
        "documents": [
            {
                "document_type": "MRI",
                "availability": "available",
            }
        ],
    }


def test_unknown_classifications_do_not_overwrite_known_state_values():
    def fake_extractor(_payload):
        return {
            "symptom_category": "unknown",
            "diagnosis_status": "unknown",
            "document_availability": "unknown",
            "patient_name": "Wisal",
        }

    result = extract_patient_details(
        [HumanMessage(content="My name is Wisal.")],
        extractor=fake_extractor,
    )

    assert result == {"patient_name": "Wisal"}


def test_pydantic_patient_details_result_is_converted_to_plain_data():
    details = PatientDetails(
        patient_name="Wisal",
        age=65,
        documents=[
            DocumentMention(
                document_type="MRI",
                availability="available",
                document_date="last month",
            )
        ],
    )

    result = extract_patient_details(
        [HumanMessage(content="I am Wisal, 65.")],
        extractor=lambda _payload: details,
    )

    assert result["patient_name"] == "Wisal"
    assert result["age"] == 65
    assert result["documents"] == [
        {
            "document_type": "MRI",
            "availability": "available",
            "document_date": "last month",
        }
    ]


def test_extractor_exception_is_propagated_for_graph_error_handling():
    def failing_extractor(_payload):
        raise RuntimeError("extractor unavailable")

    with pytest.raises(RuntimeError, match="extractor unavailable"):
        extract_patient_details(
            [HumanMessage(content="I have back pain.")],
            extractor=failing_extractor,
        )


def test_extraction_instructions_separate_main_and_associated_symptoms():
    prompt = EXTRACTION_INSTRUCTIONS.lower()
    assert "associated_symptoms: additional symptoms" in prompt
    assert "numbness in both legs" in prompt
    assert "do not place all symptoms only in the symptoms field" in prompt


def test_extraction_instructions_prioritize_report_review_preference():
    prompt = EXTRACTION_INSTRUCTIONS.lower()
    assert "patient_journey to report_review" in prompt
    assert "latest explicit preference" in prompt
    assert "having a report is not the same as asking for a review" in prompt
