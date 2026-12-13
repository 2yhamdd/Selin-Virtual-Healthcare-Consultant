
"""
Selin's LangGraph workflow.

START -> safety --+--> emergency_response -> END
                  +--> handover -> END
                  +--> extraction -> validation -> consultation -> END

Safety always runs first.

Patient extraction is merged into existing state without discarding
previously collected specialty details, documents or appointment data.

Emergency and handover responses remain fixed and are not generated
by the conversational LLM.
"""

import logging
import os
from functools import lru_cache
from typing import Any, Callable, Dict, List, Optional

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, SystemMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from extraction import extract_patient_details
from handover import (
    build_handover_summary,
    detect_human_request,
    log_notifier,
)
from language import detect_language
from prompts import build_system_prompt
from responses import (
    HANDOVER_HOLDING,
    emergency_message,
    handover_message,
    pick,
)
from safety import (
    classify_emergency_followup,
    latest_human_text,
    make_llm_assessor,
    max_urgency,
    screen_for_emergency,
)
from state import PatientIntakeState
from validation import validate_patient_information


load_dotenv()
logger = logging.getLogger(__name__)

_DEFAULT = object()


# =============================================================
# 1. MODEL
# =============================================================

@lru_cache(maxsize=1)
def get_model():
    from langchain_openai import ChatOpenAI

    api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        raise ValueError("OPENAI_API_KEY is missing.")

    return ChatOpenAI(
        model="gpt-4.1-mini",
        temperature=0.2,
        api_key=api_key,
    )


def default_responder(
    system_prompt: str,
    messages: List[Any],
) -> AIMessage:
    return get_model().invoke(
        [SystemMessage(content=system_prompt), *messages]
    )


# =============================================================
# 2. SAFE STATE MERGING
# =============================================================

def _has_value(value: Any) -> bool:
    """
    Determine whether an extracted value is meaningful.

    False and 0 are valid values and must not be discarded.
    """
    if value is None:
        return False

    if isinstance(value, str):
        return bool(value.strip())

    if isinstance(value, (list, dict)):
        return bool(value)

    return True


def merge_specialty_details(
    existing: Optional[Dict[str, Any]],
    incoming: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Merge specialty-specific information.

    New explicit values replace old values with the same key.
    Other existing details remain intact.
    """
    merged = dict(existing or {})

    for key, value in (incoming or {}).items():
        if not _has_value(value):
            continue

        old_value = merged.get(key)

        if isinstance(old_value, dict) and isinstance(value, dict):
            merged[key] = merge_specialty_details(
                old_value,
                value,
            )
        else:
            merged[key] = value

    return merged


def _document_key(document: Dict[str, Any]) -> str:
    """
    Create a normalized document type key.

    This identifies document categories, not unique uploaded files.
    """
    return " ".join(
        str(document.get("document_type", ""))
        .lower()
        .replace("_", " ")
        .split()
    )


def merge_documents(
    existing: Optional[List[Dict[str, Any]]],
    incoming: Optional[List[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    """
    Merge patient-reported document information.

    A newer mention of the same document type updates its metadata.
    Different document types remain separate.

    This is a basic intake-level merge. A later upload system should
    use unique document IDs to distinguish multiple reports of the
    same type.
    """
    merged = [
        dict(document)
        for document in (existing or [])
        if isinstance(document, dict)
    ]

    for new_document in incoming or []:
        if hasattr(new_document, "model_dump"):
            new_document = new_document.model_dump(
                exclude_none=True
            )

        if not isinstance(new_document, dict):
            continue

        key = _document_key(new_document)

        if not key:
            continue

        matching_index = next(
            (
                index
                for index, document in enumerate(merged)
                if _document_key(document) == key
            ),
            None,
        )

        if matching_index is None:
            merged.append(dict(new_document))
            continue

        current = dict(merged[matching_index])

        for field, value in new_document.items():
            if _has_value(value) and value != "unknown":
                current[field] = value

        merged[matching_index] = current

    return merged


def merge_patient_information(
    state: PatientIntakeState,
    extracted: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Produce a safe LangGraph state update from extracted patient facts.

    Only extraction-owned fields can be updated.

    This prevents the extraction model from modifying safety,
    coordinator notification, appointment confirmation or
    other operational fields.
    """

    allowed_fields = {
        "patient_name",
        "age",
        "gender",
        "country",
        "city",
        "preferred_language",
        "contact",
        "email",
        "preferred_contact_method",
        "symptom_category",
        "primary_concern",
        "symptoms",
        "symptom_duration",
        "symptom_start_date",
        "pain_location",
        "pain_severity",
        "associated_symptoms",
        "previous_diagnosis",
        "diagnosis_status",
        "medical_history",
        "current_medications",
        "allergies",
        "previous_treatments",
        "previous_investigations",
        "specialty_details",
        "documents",
        "document_availability",
        "appointment_intent",
        "patient_journey",
        "report_review_intent",
        "appointment_specialty",
        "preferred_doctor",
        "preferred_date",
        "preferred_time",
        "preferred_timezone",
        "question_status",
    }

    update: Dict[str, Any] = {}

    for key, value in extracted.items():
        if key not in allowed_fields:
            logger.warning(
                "Ignoring unsupported extraction field: %s",
                key,
            )
            continue

        if not _has_value(value):
            continue

        if key == "specialty_details":
            if isinstance(value, dict):
                update[key] = merge_specialty_details(
                    state.get("specialty_details"),
                    value,
                )
            continue

        if key == "documents":
            if isinstance(value, list):
                update[key] = merge_documents(
                    state.get("documents"),
                    value,
                )
            continue

        if key == "question_status":
            if isinstance(value, dict):
                merged_status = dict(state.get("question_status") or {})
                merged_status.update({
                    field: status
                    for field, status in value.items()
                    if status in {"answered", "unanswered", "unknown", "unavailable", "declined"}
                })
                update[key] = merged_status
            continue

        if key == "symptom_category" and value == "unknown":
            continue

        if key == "diagnosis_status" and value == "unknown":
            continue

        if key == "document_availability" and value == "unknown":
            continue

        update[key] = value

    return update


# =============================================================
# 3. GRAPH ROUTING
# =============================================================

def route_after_safety(state: PatientIntakeState) -> str:
    # A patient cannot clear an emergency episode by saying "I'm fine" or
    # "I'm safe". Only an authorized clinician/coordinator workflow may set
    # emergency_clearance_status to "cleared_by_clinician".
    if (
        state.get("emergency_flag")
        and state.get("emergency_clearance_status") != "cleared_by_clinician"
    ):
        return "emergency"

    if state.get("handover_reason") in {"patient_request", "emergency"}:
        return "handover"

    return "intake"


def emergency_followup_message(
    language: str,
    reason: Optional[str],
    symptom_status: str,
    care_status: str,
    reassurance_received: bool = False,
    last_patient_update: str = "no_update",
    followup_count: int = 1,
) -> str:
    """Return a concise follow-up without treating patient reassurance as clearance."""
    lang = (language or "en").lower().split("-")[0]

    # After the first contextual follow-up, avoid repeating the same long
    # instruction when the patient sends only acknowledgements or reassurance.
    if followup_count >= 2 and last_patient_update in {"no_update", "reassurance_only"}:
        if care_status == "contacted":
            messages = {
                "en": (
                    "Please continue following the emergency team's instructions and do not "
                    "delay care for this chat. The warning remains active until a clinician "
                    "assesses and clears it."
                ),
                "ar": (
                    "يُرجى الاستمرار في اتباع تعليمات فريق الطوارئ وعدم تأخير الرعاية لمتابعة "
                    "المحادثة. سيظل التنبيه قائماً إلى أن يقيّمك مختص طبي ويقرّر إنهاءه."
                ),
                "tr": (
                    "Lütfen acil sağlık ekibinin talimatlarına uymaya devam edin ve bu sohbet "
                    "için tıbbi yardımı geciktirmeyin. Bir sağlık uzmanı değerlendirip "
                    "sonlandırana kadar uyarı aktif kalacaktır."
                ),
            }
        else:
            messages = {
                "en": (
                    "I'm keeping the warning active because this chat cannot establish that "
                    "the risk has passed. Please prioritize medical assessment; if symptoms "
                    "are present or return, call 112 or your local emergency number."
                ),
                "ar": (
                    "سأبقي التنبيه قائماً لأن هذه المحادثة لا تستطيع التأكد من زوال الخطر. "
                    "يُرجى إعطاء الأولوية للتقييم الطبي، وإذا كانت الأعراض موجودة أو عادت "
                    "فاتصل بالطوارئ."
                ),
                "tr": (
                    "Bu sohbet riskin geçtiğini doğrulayamayacağı için uyarıyı aktif tutuyorum. "
                    "Lütfen tıbbi değerlendirmeye öncelik verin; belirtiler varsa veya geri "
                    "dönerse 112'yi arayın."
                ),
            }
        return messages.get(lang, messages["en"])

    if reason == "self_harm" and care_status == "contacted":
        messages = {
            "en": (
                "Thank you for contacting help. Please stay with someone you trust and "
                "follow the emergency team's instructions. If you feel at risk again, tell "
                "them immediately or call your local emergency number. You do not need to "
                "continue this chat instead of receiving care."
            ),
            "ar": (
                "شكراً لتواصلك مع جهة المساعدة. يُرجى البقاء مع شخص تثق به واتباع تعليمات "
                "فريق الطوارئ. إذا شعرت بأنك قد تؤذي نفسك مجدداً، فأخبرهم فوراً أو اتصل "
                "برقم الطوارئ المحلي. لا تجعل متابعة هذه المحادثة بديلاً عن تلقي الرعاية."
            ),
            "tr": (
                "Yardım aldığınız için teşekkür ederim. Güvendiğiniz biriyle birlikte kalın "
                "ve acil sağlık ekibinin talimatlarına uyun. Yeniden kendinize zarar verme "
                "riski hissederseniz bunu hemen ekibe bildirin veya yerel acil numarayı arayın. "
                "Bu sohbet, bakım almanın yerine geçmemelidir."
            ),
        }
        return messages.get(lang, messages["en"])

    if reason == "self_harm":
        messages = {
            "en": (
                "I'm still concerned about your immediate safety. If you might hurt "
                "yourself or have already taken steps to do so, call 112 or your local "
                "emergency number now, go to the nearest emergency department, and stay "
                "with someone you trust. Have you contacted emergency services or someone "
                "who can stay with you?"
            ),
            "ar": (
                "ما زلت قلقاً على سلامتك الآن. إذا كنت تفكر في إيذاء نفسك أو بدأت بالفعل، "
                "اتصل بالطوارئ على 112 أو برقم الطوارئ المحلي، وتوجّه إلى أقرب قسم طوارئ، "
                "وابقَ مع شخص تثق به. هل تواصلت مع الطوارئ أو مع شخص يمكنه البقاء معك؟"
            ),
            "tr": (
                "Güvenliğiniz konusunda hâlâ endişeliyim. Kendinize zarar verme ihtimaliniz "
                "varsa veya bunu yapmaya başladıysanız hemen 112'yi arayın ya da en yakın "
                "acil servise gidin. Güvendiğiniz birinin yanınızda kalmasını sağlayın. "
                "Acil yardım veya yanınızda kalabilecek biriyle iletişime geçtiniz mi?"
            ),
        }
        return messages.get(lang, messages["en"])

    if care_status == "contacted":
        messages = {
            "en": (
                "Thank you for telling me. Please follow the emergency team's or clinician's "
                "instructions and do not delay care to continue this chat. The warning remains "
                "active here; only a clinician can assess and clear it."
            ),
            "ar": (
                "شكراً لإخباري. يُرجى اتباع تعليمات فريق الطوارئ أو الطبيب، وعدم تأخير "
                "الرعاية الطبية لمتابعة هذه المحادثة. سيظل التنبيه قائماً هنا، ولا يمكن "
                "تقييمه أو اعتباره منتهياً إلا من قِبل مختص طبي."
            ),
            "tr": (
                "Bilgi verdiğiniz için teşekkür ederim. Acil sağlık ekibinin veya doktorun "
                "talimatlarına uyun; bu sohbet için tıbbi yardımı geciktirmeyin. Uyarı burada "
                "aktif kalacaktır; yalnızca bir sağlık uzmanı değerlendirme yapıp durumu "
                "sonlandırabilir."
            ),
        }
        return messages.get(lang, messages["en"])

    if symptom_status == "reported_resolved":
        messages = {
            "en": (
                "I'm glad the symptoms have eased. However, symptoms settling does not prove "
                "that the cause is safe. Please seek urgent medical assessment now. If symptoms "
                "return, worsen, or you feel unwell, call 112 or your local emergency number. "
                "Have you been assessed by a clinician?"
            ),
            "ar": (
                "يسعدني أن الأعراض قد خفّت، لكن زوال الأعراض لا يثبت أن السبب غير خطير. "
                "يُرجى الحصول على تقييم طبي عاجل الآن. إذا عادت الأعراض أو ازدادت أو شعرت "
                "بتوعك، فاتصل بالطوارئ على 112 أو برقم الطوارئ المحلي. هل قام طبيب بتقييم حالتك؟"
            ),
            "tr": (
                "Belirtilerin hafiflemesine sevindim. Ancak belirtilerin geçmesi, altta yatan "
                "durumun güvenli olduğu anlamına gelmez. Lütfen şimdi acil tıbbi değerlendirme "
                "alın. Belirtiler geri dönerse, kötüleşirse veya kendinizi kötü hissederseniz "
                "112'yi arayın. Bir sağlık uzmanı sizi değerlendirdi mi?"
            ),
        }
        return messages.get(lang, messages["en"])

    if symptom_status == "ongoing":
        messages = {
            "en": (
                "I'm still concerned because the warning symptom is continuing. Call 112 or "
                "your local emergency number now, or go to the nearest emergency department. "
                "Please do not wait for another message from me before seeking help."
            ),
            "ar": (
                "ما زلت قلقاً لأن العَرَض التحذيري مستمر. اتصل بالطوارئ على 112 أو برقم "
                "الطوارئ المحلي الآن، أو توجّه إلى أقرب قسم طوارئ. لا تنتظر رسالة أخرى مني "
                "قبل طلب المساعدة."
            ),
            "tr": (
                "Uyarı niteliğindeki belirti devam ettiği için hâlâ endişeliyim. Şimdi 112'yi "
                "arayın veya en yakın acil servise gidin. Yardım istemek için benden gelecek "
                "başka bir mesajı beklemeyin."
            ),
        }
        return messages.get(lang, messages["en"])

    if reassurance_received:
        messages = {
            "en": (
                "I'm glad you feel safe. But saying you are safe does not tell me whether the "
                "warning symptom has stopped or whether you have been medically assessed. "
                "Are the symptoms still present, and have you contacted emergency services or "
                "a clinician? If symptoms are ongoing, call 112 or your local emergency number now."
            ),
            "ar": (
                "يسعدني أنك تشعر بالأمان. لكن قولك إنك بخير لا يوضح ما إذا كان العَرَض التحذيري "
                "قد توقف أو ما إذا قام مختص طبي بتقييمك. هل الأعراض ما زالت موجودة؟ وهل تواصلت "
                "مع الطوارئ أو طبيب؟ إذا كانت الأعراض مستمرة، فاتصل بالطوارئ الآن."
            ),
            "tr": (
                "Kendinizi güvende hissetmenize sevindim. Ancak iyi olduğunuzu söylemeniz, "
                "uyarı belirtisinin geçtiğini veya tıbbi değerlendirme aldığınızı göstermez. "
                "Belirtiler devam ediyor mu ve acil yardım ya da bir doktorla görüştünüz mü? "
                "Belirtiler sürüyorsa şimdi 112'yi arayın."
            ),
        }
        return messages.get(lang, messages["en"])

    messages = {
        "en": (
            "I'm still concerned about the warning symptom you reported. Have you contacted "
            "emergency services or received medical care? If the symptom is still present, "
            "returns, or worsens, call 112 or your local emergency number now. Please prioritize "
            "medical help over continuing this chat."
        ),
        "ar": (
            "ما زلت قلقاً بشأن العَرَض التحذيري الذي ذكرته. هل تواصلت مع الطوارئ أو حصلت على "
            "رعاية طبية؟ إذا كان العَرَض مستمراً أو عاد أو ازداد، فاتصل بالطوارئ الآن. يُرجى "
            "تقديم طلب المساعدة الطبية على متابعة المحادثة."
        ),
        "tr": (
            "Bildirilen uyarı belirtisi konusunda hâlâ endişeliyim. Acil yardım veya tıbbi "
            "destek aldınız mı? Belirti devam ediyorsa, tekrarlarsa ya da kötüleşirse hemen "
            "112'yi arayın. Lütfen bu sohbetten önce tıbbi yardıma öncelik verin."
        ),
    }
    return messages.get(lang, messages["en"])


# =============================================================
# 4. BUILD GRAPH
# =============================================================

def build_graph(
    checkpointer=None,
    llm_assess=_DEFAULT,
    extractor: Optional[Callable] = None,
    responder: Optional[Callable] = None,
    notifier: Optional[Callable] = None,
):
    assessor = (
        make_llm_assessor()
        if llm_assess is _DEFAULT
        else llm_assess
    )

    respond = responder or default_responder
    notify = notifier or log_notifier

    # ---------------------------------------------------------
    # Coordinator notification
    # ---------------------------------------------------------


    def maybe_notify(
        state: PatientIntakeState,
        reason: str,
    ) -> Dict[str, Any]:
        """
        Attempt coordinator notification once per escalation reason.

        notified_reason tracks an attempted notification.
        coordinator_notification_status tracks delivery confirmation.
        """

        if state.get("notified_reason") == reason:
            return {}

        summary = build_handover_summary({
            **state,
            "handover_reason": reason,
        })

        update: Dict[str, Any] = {
            "handover_summary": summary,

            # Record the attempt even if delivery is not confirmed.
            # This prevents repeated notifications on every patient turn.
            "notified_reason": reason,
        }

        try:
            result = notify(summary, reason)

            if result is True:
                update["coordinator_notification_status"] = "sent"

            elif result is False:
                update["coordinator_notification_status"] = "failed"

            else:
                # None means the notifier did not confirm delivery.
                update["coordinator_notification_status"] = "pending"

        except Exception:
            logger.exception(
                "Coordinator notification failed: %s",
                reason,
            )
            update["coordinator_notification_status"] = "failed"

        return update


    # ---------------------------------------------------------
    # Node 1: Safety
    # ---------------------------------------------------------

    def safety_node(
        state: PatientIntakeState,
    ) -> Dict[str, Any]:

        messages = state.get("messages", [])
        latest = latest_human_text(messages)

        result = screen_for_emergency(
            messages,
            llm_assess=assessor,
        )

        wants_human = detect_human_request(latest)

        emergency = (
            bool(state.get("emergency_flag"))
            or bool(result["emergency_flag"])
        )

        # Track what the patient reports without interpreting it as medical
        # clearance. "I'm safe" is recorded separately from symptom resolution.
        patient_update = (
            classify_emergency_followup(latest)
            if emergency
            else "no_update"
        )
        symptom_status = state.get(
            "emergency_patient_reported_status", "unknown"
        )
        care_status = state.get("emergency_care_contact_status", "unknown")
        reassurance_received = bool(
            state.get("emergency_reassurance_received", False)
        )

        if patient_update == "symptoms_reported_resolved":
            symptom_status = "reported_resolved"
        elif patient_update == "symptoms_ongoing":
            symptom_status = "ongoing"
        elif patient_update == "care_contacted":
            care_status = "contacted"
        elif patient_update == "reassurance_only":
            reassurance_received = True

        previous_reason = state.get("handover_reason")

        urgency = max_urgency(
            state.get("urgency_level"),
            result["urgency_level"],
        )

        if emergency:
            reason = "emergency"

        elif wants_human or previous_reason == "patient_request":
            reason = "patient_request"

        elif urgency == "urgent_review":
            reason = "urgent_review"

        else:
            reason = previous_reason

        update: Dict[str, Any] = {
            "language": detect_language(
                latest,
                state.get("language"),
            ),
            "screening_status": result["screening_status"],
            "symptom_context": result["symptom_context"],
            "clarification_required": result[
                "clarification_required"
            ],
            "matched_signs": result["matched_signs"],
            "screening_source": result["screening_source"],
            "urgency_level": urgency,
            "emergency_flag": emergency,
            "emergency_episode_status": (
                "active"
                if emergency and state.get("emergency_clearance_status") != "cleared_by_clinician"
                else (
                    "cleared_by_clinician"
                    if emergency
                    else state.get("emergency_episode_status", "inactive")
                )
            ),
            "emergency_patient_reported_status": symptom_status,
            "emergency_care_contact_status": care_status,
            "emergency_reassurance_received": reassurance_received,
            "emergency_last_patient_update": (
                patient_update if emergency else state.get("emergency_last_patient_update", "no_update")
            ),
            "emergency_clearance_status": state.get(
                "emergency_clearance_status", "not_cleared"
            ),
            "human_handover": bool(
                state.get("human_handover")
                or result["human_handover"]
                or wants_human
                or emergency
            ),
            "handover_reason": reason,
        }

        if result["emergency_flag"]:
            update["emergency_reason"] = result[
                "emergency_reason"
            ]

        return update

    # ---------------------------------------------------------
    # Node 2: Emergency response
    # ---------------------------------------------------------

    def emergency_response_node(
        state: PatientIntakeState,
    ) -> Dict[str, Any]:

        # Use the language detected from the latest patient message first.
        # Fall back to the saved preference only when detection is unavailable.
        language = (
            state.get("language")
            or state.get("preferred_language")
            or "en"
        )

        symptom_status = state.get(
            "emergency_patient_reported_status", "unknown"
        )
        care_status = state.get("emergency_care_contact_status", "unknown")
        reassurance_received = bool(
            state.get("emergency_reassurance_received", False)
        )

        next_followup_count = int(state.get("emergency_followup_count", 0)) + 1

        if not state.get("emergency_message_sent") and (
            symptom_status != "reported_resolved"
            and care_status != "contacted"
        ):
            kind = (
                "self_harm"
                if state.get("emergency_reason") == "self_harm"
                else "medical"
            )
            text = emergency_message(kind, language)
            followup_count = 0
        else:
            followup_count = next_followup_count
            text = emergency_followup_message(
                language=language,
                reason=state.get("emergency_reason"),
                symptom_status=symptom_status,
                care_status=care_status,
                reassurance_received=reassurance_received,
                last_patient_update=state.get("emergency_last_patient_update", "no_update"),
                followup_count=followup_count,
            )

        update: Dict[str, Any] = {
            "messages": [AIMessage(content=text)],
            "emergency_message_sent": True,
            "emergency_followup_count": followup_count,
            "emergency_episode_status": "active",
            "human_handover": True,
        }

        update.update(
            maybe_notify(state, "emergency")
        )

        return update

    # ---------------------------------------------------------
    # Node 3: Human handover
    # ---------------------------------------------------------

    def handover_node(
        state: PatientIntakeState,
    ) -> Dict[str, Any]:
        """Prepare the latest patient facts before creating a handover summary.

        The patient should not have to repeat information simply because they
        requested a human. Extraction is attempted before the summary is built;
        if extraction fails, the existing state is preserved and handover still
        proceeds.
        """
        enriched_state: Dict[str, Any] = dict(state)
        update: Dict[str, Any] = {}

        try:
            extracted = extract_patient_details(
                state.get("messages", []),
                extractor=extractor,
            )
            if extracted:
                patient_update = merge_patient_information(state, extracted)
                enriched_state.update(patient_update)
                update.update(patient_update)
        except Exception:
            logger.exception(
                "Extraction failed during human handover; using existing patient data"
            )

        # Use the language detected from the latest patient message first.
        # Fall back to the saved preference only when detection is unavailable.
        language = (
            state.get("language")
            or state.get("preferred_language")
            or "en"
        )

        if state.get("handover_message_sent"):
            text = pick(HANDOVER_HOLDING, language)
            update["messages"] = [AIMessage(content=text)]
        else:
            update["messages"] = [
                AIMessage(content=handover_message(language))
            ]
            update["handover_message_sent"] = True

        enriched_state.update(update)
        notification_reason = (
            "emergency"
            if state.get("handover_reason") == "emergency"
            else "patient_request"
        )
        update.update(maybe_notify(enriched_state, notification_reason))
        return update

    # ---------------------------------------------------------
    # Node 4: Extraction
    # ---------------------------------------------------------

    def extraction_node(
        state: PatientIntakeState,
    ) -> Dict[str, Any]:

        try:
            extracted = extract_patient_details(
                state.get("messages", []),
                extractor=extractor,
            )

            if not extracted:
                return {}

            return merge_patient_information(
                state,
                extracted,
            )

        except Exception:
            logger.exception(
                "Extraction failed; keeping existing patient data"
            )
            return {}

    # ---------------------------------------------------------
    # Node 5: Validation
    # ---------------------------------------------------------

    def validation_node(
        state: PatientIntakeState,
    ) -> Dict[str, Any]:

        return validate_patient_information(
            dict(state)
        )

    # ---------------------------------------------------------
    # Node 6: Consultation
    # ---------------------------------------------------------

    def consultation_node(
        state: PatientIntakeState,
    ) -> Dict[str, Any]:

        messages = state.get("messages", [])

        is_first_turn = not any(
            isinstance(message, AIMessage)
            for message in messages
        )

        response = respond(
            build_system_prompt(
                dict(state),
                is_first_turn,
            ),
            messages,
        )

        update: Dict[str, Any] = {
            "messages": [response]
        }

        if state.get("urgency_level") == "urgent_review":
            update.update(
                maybe_notify(state, "urgent_review")
            )

        return update

    # =========================================================
    # 5. GRAPH STRUCTURE
    # =========================================================

    workflow = StateGraph(PatientIntakeState)

    workflow.add_node(
        "safety",
        safety_node,
    )

    workflow.add_node(
        "emergency_response",
        emergency_response_node,
    )

    workflow.add_node(
        "handover",
        handover_node,
    )

    workflow.add_node(
        "extraction",
        extraction_node,
    )

    workflow.add_node(
        "validation",
        validation_node,
    )

    workflow.add_node(
        "consultation",
        consultation_node,
    )

    workflow.add_edge(
        START,
        "safety",
    )

    workflow.add_conditional_edges(
        "safety",
        route_after_safety,
        {
            "emergency": "emergency_response",
            "handover": "handover",
            "intake": "extraction",
        },
    )

    workflow.add_edge(
        "extraction",
        "validation",
    )

    workflow.add_edge(
        "validation",
        "consultation",
    )

    workflow.add_edge(
        "emergency_response",
        END,
    )

    workflow.add_edge(
        "handover",
        END,
    )

    workflow.add_edge(
        "consultation",
        END,
    )

    return workflow.compile(
        checkpointer=(
            checkpointer
            if checkpointer is not None
            else InMemorySaver()
        )
    )


# =============================================================
# 6. DEFAULT AGENT
# =============================================================

agent = build_graph()
