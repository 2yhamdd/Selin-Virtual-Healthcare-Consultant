"""
Selin safety layer: emergency / urgent-symptom screening.

Design
------
Two independent detectors; if EITHER raises an emergency, Selin escalates.

1. HARD RULES (this file, no network, deterministic, unit-tested).
   Regex rules for English, Arabic (MSA + Libyan/Gulf/Levantine/Egyptian
   phrasing) and Turkish. Text is normalised first (Arabic diacritics and
   letter variants, Turkish diacritics, so "ağrı" and "agri" both match).
   Context (negated / historical / current) is judged per CLAUSE, next to the
   matched phrase, not across the whole message.

2. LLM CLASSIFIER (`make_llm_assessor`). Reads the last few turns, so it
   understands replies like "yes" to "any loss of bladder control?", dialect
   phrasing the rules miss, and non-listed red flags (e.g. reduced urine
   output with swelling). If the API call fails we fall back to rules only.

Policy: when context is unclear we escalate. A false alarm costs one
unnecessary "please seek care" message; a miss can cost far more.

NOT a diagnostic tool. "No warning detected" never means "safe".
"""

import logging
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 1. Text normalisation
# ---------------------------------------------------------------------------

_MARKS = re.compile("[\u064B-\u065F\u0670\u0640\u0307]")  # tashkeel, tatweel, dot
_FOLD = str.maketrans({
    # Turkish -> ASCII (patients often type without diacritics)
    "ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u",
    "â": "a", "î": "i", "û": "u",
    # Arabic letter variants
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
    "ى": "ي", "ی": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي", "ک": "ك",
})


def normalize_text(text: str) -> str:
    """Lowercase, strip Arabic marks, fold Turkish/Arabic letter variants."""
    text = unicodedata.normalize("NFKC", text or "")
    text = text.replace("İ", "i")
    text = _MARKS.sub("", text).lower()
    text = text.replace("’", "'").replace("‘", "'").replace("`", "'")
    text = text.translate(_FOLD)
    return re.sub(r"\s+", " ", text).strip()


def _c(pattern: str) -> "re.Pattern[str]":
    """Compile a pattern written in natural spelling (normalised like input)."""
    return re.compile(normalize_text(pattern))


# up to two filler words between two key words (Arabic/Turkish word order)
GAP = r"\s+(?:\w+\s+){0,2}?"

# ---------------------------------------------------------------------------
# 2. Hard rules
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Rule:
    category: str
    severity: str  # "emergency" | "clarify"
    pattern: "re.Pattern[str]"


RULES: List[Rule] = []


def _add(category: str, severity: str, *patterns: str) -> None:
    for p in patterns:
        RULES.append(Rule(category, severity, _c(p)))


# ---- Spinal (cauda equina) -------------------------------------------------
_add("spinal_warning", "emergency",
     # EN
     r"\b(?:loss of|lost|losing|cannot|can'?t|unable to|not (?:been )?able to|"
     r"no longer able to|no control (?:of|over))\b.{0,25}"
     r"\b(?:bladder|bowels?|urine|stool|pee|poop)\b",
     r"\bwet(?:ting)? (?:myself|the bed)\b|\bsoil(?:ing|ed)? myself\b",
     r"\bsaddle (?:numbness|anesthesia|anaesthesia)\b",
     r"\bnumb\w*\b.{0,25}\b(?:groin|genital\w*|private (?:area|parts?)|saddle|inner thighs?)\b",
     r"\b(?:groin|genital\w*|private (?:area|parts?))\b.{0,20}\bnumb\w*\b",
     r"\b(?:both|two) legs?\b.{0,20}\b(?:weak\w*|numb|heavy|giving (?:way|out))\b",
     r"\bweakness (?:in|of) (?:both|my) legs?\b",
     r"\b(?:can'?t|cannot|unable to)\b.{0,12}\b(?:feel|move)\b.{0,12}\b(?:my )?(?:legs?|feet|foot)\b",
     r"\b(?:sudden|suddenly|new|progressive|rapidly worsening)\b.{0,12}\bleg weakness\b",
     r"\b(?:legs?|knees?)\b.{0,10}\b(?:gave|give|giving) (?:way|out)\b",
     # AR
     r"(?:فقدان|فقد|عدم)\s+(?:ال)?(?:سيطره|تحكم|قدره)\s+(?:علي|في|ب)?\s*(?:ال)?(?:بول|براز|مثانه)",
     r"(?<!\w)(?:لا|ما|مش|مو)\s*(?:استطيع|اقدر|نقدر|قادر)\w*\s+(?:ان\s+)?\w?(?:مسك|تحكم|سيطر|حبس)\w*"
     + GAP + r"(?:ال)?(?:بول|براز|مثانه)",
     r"(?:بولي|البول|البراز)\s+(?:\w+\s+){0,2}?(?:ينزل|يخرج|يتسرب)\s+(?:\w+\s+){0,2}?(?:بدون|من غير|لا اراديا)",
     r"(?:خدر|تنميل|تنمل|نمنمه)\s+(?:\w+\s+){0,3}?(?:ال)?(?:عانه|حوض|فخذين|تناسليه)",
     r"ضعف\s+(?:\w+\s+){0,2}?(?:في\s+)?(?:كلا\s+)?(?:ال)?(?:ساقين|رجلين)",
     r"(?<!\w)(?:لا|ما|مش|مو)\s*(?:استطيع|اقدر|نقدر|اقدرش|نقدرش)\w*\s+(?:ان\s+)?\w?"
     r"(?:حرك|مشي|احس|حس)\w*" + GAP + r"(?:ب)?(?:ال)?(?:رجل|ساق)\w*",
     r"(?<!\w)(?:ما|لا|مش)\s*(?:نحس|احس|اشعر|نشعر)\w*\s+(?:ب)?(?:ال)?(?:رجل|ساق)\w*",
     # TR (folded)
     r"\bidrar\w*" + GAP + r"(?:tutamiyor|kacir(?:iyor|di|dim)|kontrol\w*\s+(?:edemiyor|kaybet))\w*",
     r"\b(?:gaita|diski|buyuk\s+tuvalet\w*)" + GAP + r"(?:tutam|kacir|kontrol\w*\s+(?:edem|kayb))\w*",
     r"\b(?:kasik|genital|cinsel\s+organ|kalca\s+arasi)\w*" + GAP + r"(?:uyus|his\s+kayb)\w*",
     r"\buyusma\w*" + GAP + r"(?:kasik|genital)\w*",
     r"\b(?:iki|her\s+iki)\s+bacag\w*" + GAP + r"(?:gucsuz|guc\s+kayb|uyus)\w*",
     r"\bbacak\w*" + GAP + r"(?:ani|yeni)\s*(?:baslayan\s+)?gucsuz\w*",
     r"\bbacak\w*" + GAP + r"(?:hissedem|oynatam|kipirdatam)\w*",
     )
_add("spinal_warning", "clarify",
     r"\bincontinen\w*\b",
     r"سلس\s+(?:ال)?(?:بول|براز)",
     r"\bidrar\s+(?:kacirma|inkontinans|kontrol\s+kayb)\w*",
     )

# ---- Cardiovascular --------------------------------------------------------
_add("cardiovascular_warning", "emergency",
     r"\bchest\b.{0,25}\b(?:pain|pains|pressure|tightness|tight|squeez\w*|crushing|heaviness|burning)\b",
     r"\b(?:pain|pressure|tightness|heaviness)\b.{0,15}\b(?:in|on|across|around) (?:my |the )?chest\b",
     r"\b(?:heart attack|cardiac arrest)\b",
     r"(?<!\w)\w?(?:الم|وجع|ضغط|ضيق|ثقل|حرقه|حرقان)\s+(?:\w+\s+){0,2}?(?:ب|ال)?صدر\w*",
     r"(?<!\w)(?:ال)?صدر\w*\s+(?:\w+\s+){0,2}?(?:يعور|يوجع|تعور|توجع|يولم|مضغوط|ضاغط|يحرق)\w*",
     r"(?<!\w)(?:جلطه|نوبه\s+قلبيه|سكته\s+قلبيه)",
     r"\bgo(?:gu|gs)\w*" + GAP + r"(?:agri|baski|sikis|yanma|burk)\w*",
     r"\bkalp\s+kriz\w*",
     )
_add("cardiovascular_warning", "clarify",
     r"\bpalpitation\w*\b",
     r"\bcarpinti\w*",
     r"(?<!\w)خفقان",
     )

# ---- Respiratory -----------------------------------------------------------
_add("respiratory_warning", "emergency",
     r"\b(?:can'?t|cannot|unable to|struggling to)\b.{0,12}\bbreath\w*\b",
     r"\bgasping\b|\bchoking\b",
     r"\b(?:severe|sudden|extreme|acute)\b.{0,12}\b(?:shortness of breath|breathlessness|difficulty breathing|trouble breathing)\b",
     r"(?<!\w)(?:لا|ما|مش|مو)\s*(?:استطيع|اقدر|نقدر|قادر)\w*\s+(?:ان\s+)?(?:ال|\w)?تنفس",
     r"\b(?:اختنق|نختنق|مختنق|بختنق)",
     r"(?:ضيق|صعوبه)\s+(?:(?:في|ال)\s*)?(?:ال)?(?:تنفس|نفس)\w*\s+(?:شديد|حاد|مفاجي)",
     r"(?:ضيق|صعوبه)\s+(?:شديد|حاد)\w*\s+(?:في\s+)?(?:ال)?(?:تنفس|نفس)",
     r"\bnefes\s+alam\w*",
     r"\bnefes\s+alma\w*" + GAP + r"(?:zorlan|zorluk|zor)\w*",
     r"\bnefesim\s+(?:kesil|daral|tikan)\w*",
     r"\bbogul\w*",
     r"\b(?:siddetli|ani|ciddi)\s+nefes\s+darlig\w*",
     )
_add("respiratory_warning", "clarify",
     r"\b(?:shortness of breath|breathless\w*|difficulty breathing|trouble breathing|hard to breathe)\b",
     r"(?:ضيق|صعوبه)\s+(?:في\s+)?(?:ال)?(?:تنفس|نفس)",
     r"(?<!\w)نفسي\s+(?:ضيق|مقطوع|قصير)",
     r"\bnefes\s+darlig\w*",
     )

# ---- Stroke / sudden neurological -----------------------------------------
_add("stroke_warning", "emergency",
     r"\b(?:face|facial|mouth)\b.{0,12}\b(?:droop\w*|sagg\w*|crooked)\b|\bfacial droop\w*\b",
     r"\bslurred (?:speech|words)\b",
     r"\b(?:sudden|suddenly)\b.{0,15}\b(?:can'?t|cannot|unable to|difficulty|trouble)\b.{0,10}\b(?:speak\w*|talk\w*|see|vision)\b",
     r"\b(?:sudden|suddenly)\b.{0,15}\b(?:loss of vision|vision loss|lost (?:my )?vision|blind\w*|double vision)\b",
     r"\b(?:weak\w*|numb\w*|paraly\w*)\b.{0,10}\bon one side\b",
     r"\b(?:one side|half) of (?:my |the )?(?:body|face)\b.{0,25}\b(?:weak\w*|numb\w*|paraly\w*)\b",
     r"\b(?:sudden|suddenly)\b.{0,25}\b(?:one side|half) of (?:my |the )?(?:body|face)\b",
     r"(?:تدلي|اعوجاج|انحراف|ميلان|التواء)\s+(?:ال)?(?:وجه|فم)\w*",
     r"(?:كلام|الكلام)\s+(?:\w+\s+)?(?:ثقيل|متلعثم|غير واضح)",
     r"(?:مفاجي\w*|فجاه|فجاءه)\s+(?:\w+\s+){0,3}?(?:لل|ال|ل)?(?:كلام|بصر|رويه)",
     r"(?:ضعف|خدر|شلل)\s+(?:\w+\s+){0,3}?(?:جانب|شق|نصف)\s+(?:\w+\s+)?(?:ال)?(?:جسم|وجه)",
     r"\byuz\w*" + GAP + r"(?:kay|sark|felc)\w*",
     r"\b(?:ani|aniden)\s+(?:\w+\s+){0,2}?(?:konusam|konusma\s+guc|gorme\s+kayb|goremiyor)\w*",
     r"\bdilim\s+dolas\w*",
     r"\b(?:bir|tek)\s+taraf\w*" + GAP + r"(?:gucsuz|uyus|felc)\w*",
     )

# ---- Consciousness / bleeding / seizure / allergy / poisoning -------------
_add("other_emergency", "emergency",
     r"\b(?:unconscious|unresponsive|passed out|fainted|blacked out|collapsed|loss of consciousness|lost consciousness)\b",
     r"\b(?:uncontrolled|severe|heavy|massive|profuse)\b.{0,10}\bbleeding\b",
     r"\bbleeding\b.{0,10}\b(?:heavily|won'?t stop|will not stop|not stopping)\b",
     r"\b(?:vomit\w*|cough\w*|spit\w*|throw\w* up)\b.{0,12}\bblood\b",
     r"\b(?:seizure|seizures|convuls\w*|fitting)\b",
     r"\b(?:throat|tongue|lips?)\b.{0,12}\b(?:swell\w*|swollen|closing)\b|\banaphyla\w*\b",
     r"\b(?:overdos\w*|poison\w*)\b",
     r"(?:فقدان|فقد)\s+(?:ال)?وعي|(?:اغمي\s+علي|اغماء|مغمي|مغشي|فقدت\s+الوعي)",
     r"نزيف\s+(?:\w+\s+)?(?:شديد|حاد|غزير|كثير|لا\s+يتوقف|مستمر)",
     r"(?:تقيا|قيء|استفراغ|كحه|بصق)\w*\s+(?:\w+\s+)?دم",
     r"(?:نوبه\s+(?:تشنج\w*|صرع)|تشنجات|تشنج(?!\s+(?:عضل|في|ب)))",
     r"\bbilinc\s+kayb\w*",
     r"\bbayil\w*",
     r"\b(?:siddetli|durmayan|kontrol\s+edilemeyen|asiri)\s+kanama\w*",
     r"\bkan\s+(?:kus|tuk)\w*",
     r"(?<!panik )\bnobet\w*|\bhavale\w*",
     )
_add("other_emergency", "clarify",
     r"\bblood\b.{0,10}\b(?:urine|stool)\b|\bbloody (?:urine|stool)\b",
     r"دم\s+(?:\w+\s+)?(?:ال)?(?:بول|براز)|بول\s+(?:دموي|مدمم|احمر)",
     r"\bidrar\w*\s+(?:\w+\s+)?kan\b|\bkanli\s+idrar\b",
     r"(?<!\w)صرع\w*",
     r"\bstroke\b",
     )

# ---- Self-harm -------------------------------------------------------------
_add("self_harm", "emergency",
     r"\b(?:kill myself|killing myself|suicid\w*|end my (?:own )?life|take my (?:own )?life|"
     r"want to die|wish i (?:was|were) dead|better off dead|hurt myself|harm myself|self[- ]harm|cut myself)\b",
     r"(?:اريد|ابي|ابغي|نبي|بغيت|عايز|بدي)\s+(?:ان\s+)?(?:اموت|نموت|انتحر|ننتحر|اقتل\s+نفسي|نقتل\s+روحي|انهي\s+حياتي)",
     r"(?<!\w)انتحار|(?<!\w)(?:انتحر|ننتحر)\w*",
     r"(?:اوذي|اجرح|ايذاء)\s+نفسي",
     r"(?<!\w)(?:تعبت|زهقت|مليت)\s+(?:من\s+)?(?:ال)?حياه",
     r"\bintihar\w*",
     r"\bolmek\s+istiyorum",
     r"\bkendime\s+zarar\w*",
     r"\bhayatima\s+son\b",
     r"\byasamak\s+istemiyorum",
     )

# ---- Kidney / urinary red flags (clarify; the LLM may upgrade) -------------
_add("urinary_warning", "clarify",
     r"\b(?:barely|hardly|not|no longer|stopped|unable to)\b.{0,10}\b(?:urinat\w*|pass(?:ing)? urine|peeing|pee)\b",
     r"\b(?:reduced|decreased|less|little|low)\s+(?:urine|urination|urine output)\b",
     r"\bno urine\b|\banuria\b|\boliguria\b",
     r"(?:قله|قليل|انقطاع|توقف|انعدام)\s+(?:\w+\s+){0,2}?(?:ال)?(?:بول|تبول)",
     r"(?<!\w)(?:ما|لا)\s*(?:نبول|ابول|اتبول|نتبول)\w*",
     r"\bidrar\w*" + GAP + r"(?:cikam|yapam|azal|hic\s+yok)\w*",
     )

# ---------------------------------------------------------------------------
# 3. Context: negation, history, "right now"
# ---------------------------------------------------------------------------

_CLAUSE_SPLIT = _c(
    r"[.!?؟،;,\n]+|\s(?:but|however|although|though|and now|and then)\s"
    r"|\s(?:لكن|ولكن|بس)\s|\s(?:ama|fakat|ancak|ve simdi)\s"
)

_PRE_NEGATION = _c(
    r"(?<!\w)(?:no|not|never|without|denies|denied|deny|don't|do not|doesn't|does not|"
    r"didn't|did not|haven't|have not|hasn't|has not|none|free of|negative for"
    r"|لا اعاني من|لا اعاني|ليس لدي|ليس عندي|لا يوجد|لا توجد|لا اشعر ب|لا اشكو من|بدون|"
    r"لم اعان من|لم يحدث|ما عنديش|ما عندي|مافيش|ما حصلش|hic|olmadan)(?!\w)"
)
_NOT_A_DENIAL = _c(
    r"(?:not|never) (?:sure|certain)|unsure|(?:don't|do not) know|not know"
)
_POST_NEGATION = _c(
    r"(?<!\w)(?:yok|degil|yasamiyorum|yasamadim|hissetmiyorum|olmadi|olmuyor)(?!\w)"
)

_HISTORICAL = _c(
    r"\b(?:used to|previously|in the past|(?:years?|decades?) ago|last year|as a child|childhood|"
    r"when i was (?:a )?(?:child|kid|young|younger)|history of)\b"
    r"|\b(?:my )?(?:father|mother|dad|mom|brother|sister|grandfather|grandmother|uncle|aunt|family)\b.{0,15}\b(?:had|has|died|history)\b"
    r"|منذ\s+(?:سنه|سنتين|\d+\s+سنوات|ثلاث\s+سنوات|عده\s+سنوات)|قبل\s+(?:سنه|سنتين|\d+\s+سنوات|سنوات)"
    r"|العام\s+الماضي|في\s+الماضي|(?<!\w)سابقا|في\s+السابق|طفولتي|وانا\s+صغير"
    r"|(?:والدي|ابوي|امي|والدتي|اخي|اختي|جدي|جدتي)\s+(?:\w+\s+){0,3}?(?:توفي|توفى|اصيب|عانى|كان)"
    r"|(?:iki|uc|dort|bes|\d+)\s+yil\s+once|yillar\s+once|gecen\s+yil|gecmiste|onceden|cocukken|eskiden"
    r"|\b(?:babam|annem|kardesim|dedem|ninem|ablam|abim)\b.{0,20}\b(?:gecirdi|vefat|oldu|vardi)\b"
)
_CURRENT = _c(
    r"\b(?:now|currently|today|tonight|right now|at the moment|just now|this (?:morning|evening)|"
    r"since (?:yesterday|today|this morning))\b"
    r"|(?<!\w)(?:الان|حاليا|اليوم|هسه|توا|دلوقتي)(?!\w)"
    r"|\b(?:simdi|su\s+an|suan|bugun)\b"
)


def split_clauses(text: str) -> List[str]:
    return [c.strip() for c in _CLAUSE_SPLIT.split(normalize_text(text)) if c and c.strip()]


def _context(clause: str, match: "re.Match[str]") -> str:
    """Return 'negated', 'historical' or 'current' for one match in its clause."""
    prefix = " ".join(clause[: match.start()].split()[-4:])
    prefix = _NOT_A_DENIAL.sub(" ", prefix)
    suffix = " ".join(clause[match.end():].split()[:3])
    if _PRE_NEGATION.search(prefix) or _POST_NEGATION.search(suffix):
        return "negated"
    if _HISTORICAL.search(clause) and not _CURRENT.search(clause):
        return "historical"
    return "current"  # unclear context is treated as current (safety first)


# ---------------------------------------------------------------------------
# 4. Rule-based screening of one piece of text
# ---------------------------------------------------------------------------

def build_screening_result(
    *,
    emergency_flag: bool = False,
    urgency_level: str = "routine",
    screening_status: str = "no_warning_detected",
    human_handover: bool = False,
    emergency_reason: Optional[str] = None,
    matched_signs: Optional[List[Dict[str, str]]] = None,
    context: Optional[str] = None,
    clarification_required: bool = False,
    source: str = "rules",
) -> Dict[str, Any]:
    return {
        "emergency_flag": emergency_flag,
        "urgency_level": urgency_level,
        "screening_status": screening_status,
        "human_handover": human_handover,
        "emergency_reason": emergency_reason,
        "matched_signs": matched_signs or [],
        "symptom_context": context,
        "clarification_required": clarification_required,
        "screening_source": source,
    }


def screen_text(text: str) -> Dict[str, Any]:
    """Screen one patient message with the hard rules only."""
    findings: List[Dict[str, str]] = []
    for clause in split_clauses(text):
        for rule in RULES:
            for m in rule.pattern.finditer(clause):
                findings.append({
                    "category": rule.category,
                    "severity": rule.severity,
                    "context": _context(clause, m),
                    "text": m.group(0).strip(),
                })

    emergencies = [f for f in findings
                   if f["severity"] == "emergency" and f["context"] == "current"]
    if emergencies:
        primary = next((f for f in emergencies if f["category"] == "self_harm"),
                       emergencies[0])
        return build_screening_result(
            emergency_flag=True, urgency_level="emergency",
            screening_status="emergency_concern", human_handover=True,
            emergency_reason=primary["category"], matched_signs=findings,
            context="current",
        )

    unclear = [f for f in findings
               if (f["severity"] == "clarify" and f["context"] == "current")
               or (f["severity"] == "emergency" and f["context"] == "historical")]
    if unclear:
        return build_screening_result(
            urgency_level="needs_clarification",
            screening_status="clarification_required",
            emergency_reason=unclear[0]["category"], matched_signs=findings,
            context=unclear[0]["context"], clarification_required=True,
        )

    return build_screening_result(
        matched_signs=findings,
        context="negated" if findings else None,
    )


# ---------------------------------------------------------------------------
# 5. LLM classifier (second opinion)
# ---------------------------------------------------------------------------

CLASSIFIER_PROMPT = """You are a medical-safety triage classifier for a medical-tourism
coordination service. You do NOT diagnose and you do NOT talk to the patient.
Read the conversation and judge ONLY the patient's LATEST message, using earlier
turns for context (for example a bare "yes" answering an assistant question about
a warning symptom).

The patient may write in English, Arabic (Modern Standard or any dialect: Libyan,
Egyptian, Gulf, Levantine, Maghrebi), Turkish, or mix languages and spellings.

urgency:
- "emergency": a current symptom or situation that may need emergency care now.
  Examples: chest pain/pressure, severe or sudden breathing difficulty, stroke
  signs (face droop, slurred or lost speech, sudden one-sided weakness or vision
  loss), loss of bladder/bowel control or saddle numbness with back pain, new
  weakness in both legs, seizure, fainting, heavy bleeding, vomiting or coughing
  blood, severe allergic reaction, overdose or poisoning, thoughts of suicide or
  self-harm. Also applies when the patient describes someone ELSE in such a state.
- "urgent_review": not an emergency, but a clinician should look at it promptly
  (for example sharply reduced urine output with swelling or abnormal kidney
  tests, new worsening symptoms, fever with a serious condition, rapidly
  worsening known disease).
- "routine": everything else, including long-standing stable symptoms, past
  events, and symptoms the patient explicitly denies.

Rules: symptom_is_current is false for events clearly in the past or denied.
Do not flag chronic, stable, previously known symptoms as emergencies. If you
are genuinely unsure between emergency and urgent_review, choose emergency.
category is one of: spinal, cardiovascular, respiratory, stroke, bleeding,
seizure, allergy, poisoning, self_harm, urinary_kidney, other, none."""


@lru_cache(maxsize=1)
def _assessment_schema():
    from typing import Literal
    from pydantic import BaseModel, Field

    class SafetyAssessment(BaseModel):
        urgency: Literal["emergency", "urgent_review", "routine"]
        category: Literal[
            "spinal", "cardiovascular", "respiratory", "stroke", "bleeding",
            "seizure", "allergy", "poisoning", "self_harm", "urinary_kidney",
            "other", "none",
        ] = "none"
        symptom_is_current: bool = Field(default=True)
        reason: str = Field(default="")

    return SafetyAssessment


def message_text(message: Any) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            p if isinstance(p, str) else p.get("text", "")
            for p in content if isinstance(p, (str, dict))
        )
    return str(content or "")


def is_human_message(message: Any) -> bool:
    return getattr(message, "type", None) == "human" or \
        message.__class__.__name__ == "HumanMessage"


def latest_human_text(messages: List[Any]) -> str:
    for message in reversed(messages or []):
        if is_human_message(message):
            return message_text(message)
    return ""


def make_llm_assessor(model_name: str = "gpt-4.1-mini") -> Callable[[List[Any]], Dict[str, Any]]:
    """Build the default LLM assessor. Imported lazily so tests need no API."""

    def assess(messages: List[Any]) -> Dict[str, Any]:
        from langchain_core.messages import HumanMessage, SystemMessage
        from langchain_openai import ChatOpenAI

        transcript = "\n".join(
            f"{'PATIENT' if is_human_message(m) else 'ASSISTANT'}: {message_text(m)}"
            for m in (messages or [])[-6:]
        )
        classifier = ChatOpenAI(model=model_name, temperature=0).with_structured_output(
            _assessment_schema()
        )
        result = classifier.invoke([
            SystemMessage(content=CLASSIFIER_PROMPT),
            HumanMessage(content=f"CONVERSATION:\n{transcript}\n\nClassify the latest PATIENT message."),
        ])
        return result.model_dump()

    return assess


# ---------------------------------------------------------------------------
# 7. Patient-reported updates during an active emergency episode
# ---------------------------------------------------------------------------

def classify_emergency_followup(text: str) -> str:
    """
    Classify only explicit patient-reported updates after an emergency alert.

    This function does NOT clear an emergency, determine medical safety, or
    replace clinician assessment. "I'm safe"/"I'm fine" is deliberately kept
    separate from a report that symptoms have resolved.
    """
    value = normalize_text(text)

    care_patterns = (
        r"\b(?:called|contacted|spoke to|talked to)\b.{0,35}\b(?:emergency|ambulance|paramedic|doctor|hospital|112|911)\b",
        r"\b(?:ambulance|paramedics?)\b.{0,25}\b(?:here|coming|arrived|called)\b",
        r"\b(?:at|in)\s+(?:the\s+)?(?:emergency department|hospital)\b",
        r"\b(?:112|911)\s+(?:called|answered|on the way)\b",
        r"(?:اتصلت|كلمت|بلغت)\s*(?:بال)?(?:اسعاف|الاسعاف|الطوارئ|المستشفى|الطبيب)",
        r"(?:جاء|وصل)\s*(?:الاسعاف|الإسعاف)",
        r"(?:ambulans|112)\s*(?:aradim|cagirdim|geldi)",
        r"(?:acile|hastaneye)\s*(?:gittim|basvurdum)",
        r"(?:doktorla|doktorumla)\s*(?:konustum|gorusdum)",
    )
    if any(re.search(normalize_text(pattern), value) for pattern in care_patterns):
        return "care_contacted"

    ongoing_patterns = (
        r"\b(?:still|continues?|ongoing|has not stopped|hasn't stopped|not gone away|still have)\b",
        r"(?:ما زال|لا زال|لسه|مستمر|مستمرة|ما وقفش|ما زال عندي)",
        r"\b(?:hala|devam ediyor|gecmedi|bitmedi)\b",
    )
    if any(re.search(normalize_text(pattern), value) for pattern in ongoing_patterns):
        return "symptoms_ongoing"

    resolved_patterns = (
        r"\b(?:symptoms?|pain|pressure|numbness|weakness|breathing difficulty)\b.{0,30}\b(?:stopped|resolved|gone|disappeared|passed|cleared up)\b",
        r"\b(?:stopped|resolved|gone|disappeared|passed)\b.{0,30}\b(?:now|completely|the pain|the symptoms?)\b",
        r"\b(?:no longer|not anymore)\b.{0,25}\b(?:have|feel|experiencing)\b",
        r"(?:راح|اختفى|اختفت|وقف|انتهى|انتهت)\s*(?:الالم|الألم|الاعراض|الأعراض|الوجع)?",
        r"(?:الالم|الألم|الاعراض|الأعراض|الوجع)\s+(?:راح|اختفى|اختفت|وقف|انتهى|انتهت)",
        r"(?:ما عاد|لم يعد)\s*(?:فيه|عندي)\s*(?:الم|ألم|وجع|اعراض|أعراض)",
        r"\b(?:gecti|gectiler|durdu|kayboldu|artik yok|kalmadi)\b",
        r"\b(?:agri|sikayet|belirti)\w*\b.{0,25}\b(?:gecti|durdu|kayboldu)\b",
    )
    if any(re.search(normalize_text(pattern), value) for pattern in resolved_patterns):
        return "symptoms_reported_resolved"

    reassurance_patterns = (
        r"\b(?:i am|i'm|im)\s+(?:safe|fine|okay|ok|all right)\b",
        r"\b(?:safe now|i feel fine|don't worry|do not worry)\b",
        r"(?:انا|أنا)\s*(?:بخير|تمام|امان|بأمان)",
        r"(?:ما تخافش|لا تقلق|اطمن)",
        r"\b(?:iyiyim|iyiyim simdi|guvendeyim|sorun yok)\b",
    )
    if any(re.search(normalize_text(pattern), value) for pattern in reassurance_patterns):
        return "reassurance_only"

    return "no_update"


# ---------------------------------------------------------------------------
# 6. Combined screening used by the graph
# ---------------------------------------------------------------------------

_RANK = {"routine": 0, "not_assessed": 0, "needs_clarification": 1,
         "urgent_review": 2, "emergency": 3}


def max_urgency(a: Optional[str], b: Optional[str]) -> str:
    a, b = a or "routine", b or "routine"
    return a if _RANK.get(a, 0) >= _RANK.get(b, 0) else b


def screen_for_emergency(
    messages: List[Any],
    llm_assess: Optional[Callable[[List[Any]], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Screen the latest patient message (rules + optional LLM classifier)."""
    text = latest_human_text(messages)
    if not text.strip():
        return build_screening_result(urgency_level="not_assessed",
                                      screening_status="not_assessed")

    result = screen_text(text)

    verdict: Optional[Dict[str, Any]] = None
    if llm_assess is not None:
        try:
            verdict = llm_assess(messages)
        except Exception:  # noqa: BLE001 - never let the classifier break the chat
            logger.exception("LLM safety classifier failed; using rules only")
    if not verdict:
        return result

    result["screening_source"] = "rules+llm"
    urgency = verdict.get("urgency", "routine")
    current = bool(verdict.get("symptom_is_current", True))
    category = verdict.get("category") or "other"
    sign = {"category": f"llm_{category}", "severity": urgency,
            "context": "current" if current else "historical",
            "text": verdict.get("reason", "")}

    if urgency == "emergency" and not result["emergency_flag"]:
        result["matched_signs"].append(sign)
        if current:
            result.update(
                emergency_flag=True, urgency_level="emergency",
                screening_status="emergency_concern", human_handover=True,
                emergency_reason=category if category != "none" else "other",
                symptom_context="current", clarification_required=False,
            )
        else:
            result.update(
                urgency_level=max_urgency(result["urgency_level"], "needs_clarification"),
                screening_status="clarification_required",
                clarification_required=True, symptom_context="historical",
                emergency_reason=result["emergency_reason"] or category,
            )
    elif urgency == "urgent_review" and not result["emergency_flag"]:
        result["matched_signs"].append(sign)
        result.update(
            urgency_level="urgent_review", human_handover=True,
            screening_status="urgent_review",
            emergency_reason=result["emergency_reason"] or category,
        )
    return result
