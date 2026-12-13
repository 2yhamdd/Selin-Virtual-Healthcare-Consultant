# Selin Phase 3 — Emergency Safety Redesign

## Files included
Replace these five complete files in the existing project:
- `safety.py`
- `graph.py`
- `state.py`
- `tests/test_safety.py`
- `tests/test_graph.py`

Do not replace `.env`, other application modules, or the `coordination/` package.

## What changed
- Preserves the existing rule-based emergency screening rules in English, Arabic and Turkish.
- Tracks patient-reported symptom status separately: unknown, ongoing, or reportedly resolved.
- Tracks whether the patient reports contacting emergency services or a clinician.
- Records reassurance such as "I'm safe" separately; reassurance never clears an emergency.
- Keeps an emergency active until an authorized clinician/coordinator workflow sets
  `emergency_clearance_status` to `cleared_by_clinician`.
- Replaces the repeated fixed emergency follow-up with context-sensitive responses.
- Keeps the emergency notification deduplicated by the existing notification mechanism.
- Adds tests for symptom resolution, ongoing symptoms, emergency service contact,
  and reassurance that must not be treated as medical clearance.

## Important limitation
This phase adds the state field and routing rule for clinician clearance, but does not
create a coordinator dashboard or a trusted coordinator command/API to set that field.
Until that authorized workflow exists, an emergency remains escalated. Do not let the
patient-facing LLM or ordinary patient messages set `emergency_clearance_status`.

The existing `112` wording is retained for compatibility with the current application
and tests. For patients outside Türkiye, production deployment should use a verified
country-specific emergency number or say "your local emergency number".

## Installation
1. Back up the current five files.
2. Extract this ZIP into the project root and allow the five files to be replaced.
3. Run the focused tests:
   `pytest -q tests/test_safety.py tests/test_graph.py`
4. If those pass, run the project suites:
   `pytest -q tests tests_coordination`

The standalone `test_openai.py` may still fail if the OpenAI API key is expired. That
is separate from these offline safety tests; do not include standalone live API scripts
in the regression command.
