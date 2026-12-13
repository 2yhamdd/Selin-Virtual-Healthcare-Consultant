"""Lightweight language detection for Selin (Arabic / Turkish / English).

The detector prioritizes explicit language requests and script-level signals.
For Latin-script messages it scores Turkish vocabulary and grammar instead of
switching on a single Turkish character. This avoids false Turkish detection
when an English patient mentions Türkiye, Istanbul, Medipol, or a Turkish name.

Public API: detect_language(text, previous=None) -> "ar" | "tr" | "en" | previous
"""

import re
from typing import Optional

_ARABIC = re.compile(r"[\u0600-\u06FF]")
_LATIN = re.compile(r"[A-Za-z\u00C0-\u024F]")
_WORD_PATTERN = re.compile(r"[a-z]+")

_TURKISH_TRANSLATION = str.maketrans({
    "ç": "c", "Ç": "c", "ğ": "g", "Ğ": "g",
    "ı": "i", "İ": "i", "I": "i", "ö": "o", "Ö": "o",
    "ş": "s", "Ş": "s", "ü": "u", "Ü": "u",
})


def _normalize_turkish(text: str) -> str:
    return text.translate(_TURKISH_TRANSLATION).lower()


# Distinctive vocabulary after Turkish diacritics have been normalized.
_TURKISH_WORDS = {
    "acil", "ameliyat", "agrim", "agri", "gogsumde", "bugun",
    "doktor", "hastane", "randevu", "yarin", "saat", "istiyorum",
    "istemiyorum", "lutfen", "tesekkurler", "nefes", "gogus",
    "idrar", "bacak", "kasik", "basim", "tedavi", "muayene",
    "sonuc", "rapor", "tahlil", "kanser", "tumor", "kemoterapi",
    "radyoterapi", "yuruyemiyorum", "gelebilirim", "konus",
    "konusabilir", "turkce", "ingilizce", "arapca", "merhaba",
    "gecmis", "olsun", "nerede", "ne", "zaman", "istiyorum",
}

_TURKISH_VERB = re.compile(
    r"\b[a-z]{2,}(?:iyorum|uyorum|iyorum|uyorum|iyoruz|uyoruz|"
    r"iyorum|yim|yim|yum|yum|acak|ecek|abilir|ebilir|"
    r"misim|misim|musum|musum)\b",
    re.IGNORECASE,
)

_TURKISH_PHRASES = (
    r"\bbel\s+(?:agrim|agri)\b",
    r"\b(?:gogsumde|gogusumde)\s+agri\b",
    r"\bnefes\s+alamiyorum\b",
    r"\b(?:yarin|bugun)\s+.*\b(?:randevu|saat)\b",
    r"\b(?:randevu|muayene)\s+istiyorum\b",
)


def _explicit_language_request(text: str) -> Optional[str]:
    """Detect direct requests to speak or respond in a particular language."""
    normalized = re.sub(r"\s+", " ", _normalize_turkish(text)).strip()

    english_patterns = (
        r"\b(?:speak|talk|reply|respond|write|answer)\s+(?:to me\s+)?(?:in\s+)?english\b",
        r"\b(?:please\s+)?use\s+english\b",
        r"\benglish\s+(?:please|only)\b",
        r"\bfrom now on.*\benglish\b",
    )
    turkish_patterns = (
        r"\b(?:speak|talk|reply|respond|write|answer)\s+(?:to me\s+)?(?:in\s+)?turkish\b",
        r"\b(?:please\s+)?use\s+turkish\b",
        r"\b(?:turkce|turkish)\s+(?:konus|konusur musun|cevap ver|yaz|lutfen|please)\b",
        r"\b(?:benimle\s+)?turkce\s+konus\b",
        r"\bcevaplari?\s+turkce\s+ver\b",
        r"\bfrom now on.*\bturkish\b",
    )
    arabic_patterns = (
        r"\b(?:speak|talk|reply|respond|write|answer)\s+(?:to me\s+)?(?:in\s+)?arabic\b",
        r"\b(?:please\s+)?use\s+arabic\b",
        r"\barabic\s+(?:please|only)\b",
        r"\bfrom now on.*\barabic\b",
    )

    if any(re.search(pattern, normalized) for pattern in english_patterns):
        return "en"
    if any(re.search(pattern, normalized) for pattern in turkish_patterns):
        return "tr"
    if any(re.search(pattern, normalized) for pattern in arabic_patterns):
        return "ar"

    arabic_switch_patterns = (
        r"(احكي|تكلم|كلمني|رد|جاوب|اكتب).{0,25}(بالعربي|بالعربية|عربي)",
        r"(خلينا|اريد|أريد|ابي|بدي|نبي).{0,25}(عربي|بالعربي|بالعربية)",
        r"(من فضلك|لو سمحت|رجاء).{0,20}(عربي|بالعربي|بالعربية)",
    )
    if any(re.search(p, text, re.IGNORECASE) for p in arabic_switch_patterns):
        return "ar"

    arabic_to_english = (
        r"(احكي|تكلم|كلمني|رد|جاوب|اكتب).{0,30}(بالانجليزي|بالإنجليزي|بالانجليزية|بالإنجليزية|انجليزي|إنجليزي)",
        r"(اريد|أريد|ابي|بدي|نبي|خلينا).{0,30}(انجليزي|إنجليزي|بالانجليزي|بالإنجليزي)",
    )
    arabic_to_turkish = (
        r"(احكي|تكلم|كلمني|رد|جاوب|اكتب).{0,30}(بالتركي|بالتركية|تركي)",
        r"(اريد|أريد|ابي|بدي|نبي|خلينا).{0,30}(تركي|بالتركي|بالتركية)",
    )
    if any(re.search(p, text, re.IGNORECASE) for p in arabic_to_english):
        return "en"
    if any(re.search(p, text, re.IGNORECASE) for p in arabic_to_turkish):
        return "tr"

    if re.search(r"\b(?:arapca|arapca olarak|arapca konus|arapca cevap ver)\b", normalized):
        return "ar"
    if re.search(r"\b(?:ingilizce|ingilizce olarak|ingilizce konus|ingilizce cevap ver)\b", normalized):
        return "en"

    return None


def detect_language(text: str, previous: Optional[str] = None) -> Optional[str]:
    """Return Arabic, Turkish or English; retain the previous language if unclear."""
    text = (text or "").strip()
    if not text:
        return previous

    explicit = _explicit_language_request(text)
    if explicit:
        return explicit

    arabic_count = len(_ARABIC.findall(text))
    latin_count = len(_LATIN.findall(text))
    if arabic_count >= 2 and arabic_count >= latin_count:
        return "ar"

    if latin_count < 3:
        return previous

    normalized = _normalize_turkish(text)
    words = set(_WORD_PATTERN.findall(normalized))
    score = len(words & _TURKISH_WORDS)

    if any(re.search(pattern, normalized) for pattern in _TURKISH_PHRASES):
        return "tr"

    # A greeting/short conventional phrase can identify Turkish on its own.
    if words and words.issubset({"merhaba", "tesekkurler", "lutfen", "evet", "hayir", "tamam"}):
        return "tr"

    if score >= 2:
        return "tr"

    if score >= 1 and _TURKISH_VERB.search(normalized):
        return "tr"

    # A place name or a single Turkish character is not enough to change language.
    return "en"
