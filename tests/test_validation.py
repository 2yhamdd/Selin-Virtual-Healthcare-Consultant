from validation import validate_patient_information

BASE = {"patient_name": "Ahmed", "age": 55, "symptoms": "Back pain",
        "symptom_duration": "Three months", "country": "Libya"}


def test_empty_patient_is_missing_core_fields():
    r = validate_patient_information({})
    assert set(r["missing_information"]) == {
        "patient_name", "age", "symptoms", "symptom_duration", "country"}
    assert r["intake_complete"] is False


def test_back_pain_by_category_requires_specifics():
    r = validate_patient_information({**BASE, "symptom_category": "back_spine"})
    assert r["missing_information"] == ["pain_location", "pain_severity", "associated_symptoms"]
    assert r["recommended_department"].startswith("Neurosurgery")


def test_back_pain_fallback_works_without_category():
    r = validate_patient_information(BASE)
    assert "pain_location" in r["missing_information"]


def test_arabic_back_pain_is_recognised():
    r = validate_patient_information({**BASE, "symptoms": "ألم الظهر"})
    assert "pain_location" in r["missing_information"]


def test_complete_back_pain_case():
    full = {**BASE, "symptom_category": "back_spine", "pain_location": "lower back",
            "pain_severity": "moderate", "associated_symptoms": "tingling in legs"}
    r = validate_patient_information(full)
    assert r["missing_information"] == [] and r["intake_complete"] is True


def test_kidney_case_uses_its_own_questions():
    r = validate_patient_information({**BASE, "symptoms": "swollen ankles",
                                      "symptom_category": "kidney_urology"})
    assert r["missing_information"] == ["associated_symptoms", "previous_investigations"]
    assert "pain_location" not in r["missing_information"]
    assert r["recommended_department"] == "Nephrology or Urology"


def test_unknown_category_only_needs_core_fields():
    r = validate_patient_information({**BASE, "symptoms": "fatigue", "symptom_category": "other"})
    assert r["intake_complete"] is True
    assert "recommended_department" not in r
