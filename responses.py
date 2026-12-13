"""Fixed, pre-approved patient-facing messages (never LLM-generated).

Emergency and handover wording must be predictable and reviewable, so it lives
here as plain text in Arabic, English and Turkish. Have a clinician and a native
speaker of each language review it before launch.

COORDINATOR_NOTIFICATION_LIVE
-----------------------------
Selin must never tell a patient that a person has been alerted unless that is
true. Keep this False until `notifier` in graph.build_graph is wired to a real
channel (email, WhatsApp, CRM task...). When False, the "a coordinator has been
alerted" sentences are left out automatically.
"""

COORDINATOR_NOTIFICATION_LIVE = False

SUPPORTED_LANGUAGES = ("en", "ar", "tr")

EMERGENCY_MEDICAL = {
    "en": (
        "I'm concerned about what you've just described. Some of these symptoms can "
        "be a medical emergency. Please call your local emergency number now (for "
        "example 112 in Türkiye) or go to the nearest emergency department, and "
        "don't wait for an online consultation. If someone is with you, ask them to "
        "stay with you and help you get there. I'm pausing our routine questions so "
        "you can focus on getting care. — Selin, TipWay's AI assistant"
    ),
    "ar": (
        "أنا قلقة بشأن ما ذكرته للتو، فبعض هذه الأعراض قد تكون حالة طارئة. "
        "يُرجى الاتصال برقم الطوارئ المحلي الآن (مثل 112 في تركيا) أو التوجّه إلى أقرب "
        "قسم طوارئ، ولا تنتظر استشارة عبر الإنترنت. وإن كان معك أحد فاطلب منه البقاء "
        "بجانبك ومساعدتك على الوصول. سأوقف أسئلتنا المعتادة الآن ليكون تركيزك على "
        "الحصول على الرعاية. — سلين، مساعدة تيب واي الذكية"
    ),
    "tr": (
        "Az önce anlattıklarınız beni endişelendirdi. Bu belirtilerden bazıları acil bir "
        "durum olabilir. Lütfen şimdi yerel acil numarayı arayın (Türkiye'de 112) veya en "
        "yakın acil servise gidin; çevrimiçi görüşmeyi beklemeyin. Yanınızda biri varsa "
        "yanınızda kalmasını ve ulaşmanıza yardım etmesini isteyin. Bakım almaya "
        "odaklanabilmeniz için olağan sorularımıza ara veriyorum. — Selin, TipWay'in "
        "yapay zekâ asistanı"
    ),
}

EMERGENCY_SELF_HARM = {
    "en": (
        "I'm really sorry you're feeling this way, and I'm glad you told me. Your "
        "safety matters most right now. If you might act on these thoughts or you're "
        "in immediate danger, please call your local emergency number now (for example "
        "112 in Türkiye) or go to the nearest emergency department. If you can, reach "
        "out to someone you trust and ask them to stay with you. I'm an AI assistant, "
        "so I can't take the place of a person, but I'm here to talk if you'd like."
    ),
    "ar": (
        "يؤسفني أنك تمر بهذا، وأنا سعيدة لأنك أخبرتني. سلامتك هي الأهم الآن. إن كنت قد "
        "تتصرف بناءً على هذه الأفكار أو كنت في خطر فوري، فاتصل برقم الطوارئ المحلي الآن "
        "(مثل 112 في تركيا) أو توجّه إلى أقرب قسم طوارئ. وإن استطعت، تواصل مع شخص تثق به "
        "واطلب منه البقاء معك. أنا مساعدة ذكية ولا أستطيع أن أحلّ محل إنسان، لكنني هنا "
        "للحديث معك إن رغبت."
    ),
    "tr": (
        "Böyle hissettiğinizi duyduğuma üzüldüm, bana söylediğiniz için teşekkür ederim. "
        "Şu anda en önemli şey güvenliğiniz. Bu düşünceler doğrultusunda hareket "
        "edebileceğinizi düşünüyorsanız ya da hemen tehlikedeyseniz lütfen yerel acil "
        "numarayı arayın (Türkiye'de 112) veya en yakın acil servise gidin. Mümkünse "
        "güvendiğiniz birine ulaşın ve yanınızda kalmasını isteyin. Ben bir yapay zekâ "
        "asistanıyım, bir insanın yerini tutamam ama konuşmak isterseniz buradayım."
    ),
}

EMERGENCY_FOLLOWUP = {
    "en": (
        "I'm still concerned about the symptoms you described. If they are ongoing or "
        "getting worse, please contact emergency services or go to the nearest "
        "emergency department now. I'm keeping routine questions paused. Please tell "
        "me if you're safe or if anything has changed."
    ),
    "ar": (
        "ما زلت قلقة بشأن الأعراض التي وصفتها. إن كانت مستمرة أو تزداد سوءًا، فيُرجى "
        "الاتصال بالطوارئ أو التوجّه إلى أقرب قسم طوارئ الآن. سأبقي أسئلتنا المعتادة "
        "متوقفة. أخبرني من فضلك إن كنت بأمان أو إن تغيّر شيء."
    ),
    "tr": (
        "Anlattığınız belirtiler konusunda hâlâ endişeliyim. Devam ediyorlarsa veya "
        "kötüleşiyorsa lütfen şimdi acil servisi arayın ya da en yakın acil servise "
        "gidin. Olağan soruları askıda tutuyorum. Güvende olup olmadığınızı veya bir "
        "şeyin değişip değişmediğini lütfen yazın."
    ),
}

COORDINATOR_ALERTED = {
    "en": " I've also flagged this conversation for a TipWay coordinator so a person can follow up with you.",
    "ar": " كما أبلغت منسّق تيب واي بهذه المحادثة ليتواصل معك شخص حقيقي.",
    "tr": " Bu konuşmayı bir TipWay koordinatörüne ilettim; bir kişi sizinle iletişime geçecek.",
}

HANDOVER_LIVE = {
    "en": ("Of course. I'm passing this conversation to a TipWay coordinator together "
           "with a summary, so you won't need to repeat yourself. A team member will "
           "continue with you here."),
    "ar": ("بالتأكيد. سأحوّل هذه المحادثة إلى منسّق من تيب واي مع ملخص لها، حتى لا تضطر "
           "إلى التكرار. سيتابع معك أحد أعضاء الفريق هنا."),
    "tr": ("Elbette. Tekrar anlatmak zorunda kalmamanız için bu konuşmayı özetiyle birlikte "
           "bir TipWay koordinatörüne aktarıyorum. Bir ekip üyesi sizinle burada devam edecek."),
}
HANDOVER_NOT_LIVE = {
    "en": ("Of course. I've prepared a summary of our conversation so you won't need to "
           "repeat yourself. Please contact the TipWay team directly through tipway.net "
           "and mention this conversation."),
    "ar": ("بالتأكيد. لقد أعددت ملخصًا لمحادثتنا حتى لا تضطر إلى التكرار. يُرجى التواصل "
           "مع فريق تيب واي مباشرة عبر tipway.net مع الإشارة إلى هذه المحادثة."),
    "tr": ("Elbette. Tekrar anlatmak zorunda kalmamanız için konuşmamızın bir özetini "
           "hazırladım. Lütfen tipway.net üzerinden TipWay ekibiyle doğrudan iletişime "
           "geçin ve bu konuşmadan söz edin."),
}
HANDOVER_HOLDING = {
    "en": "Your request to speak with a person is noted. I won't continue the intake questions. Is there anything urgent I should know about your health right now?",
    "ar": "تم تسجيل طلبك للتحدث مع شخص. لن أواصل أسئلة التقييم. هل هناك أي أمر صحي عاجل ينبغي أن أعرفه الآن؟",
    "tr": "Bir kişiyle görüşme talebiniz not edildi. Ön görüşme sorularına devam etmeyeceğim. Şu anda sağlığınızla ilgili acil bir durum var mı?",
}


def pick(table: dict, language: str | None) -> str:
    return table.get(language or "en", table["en"])


def emergency_message(kind: str, language: str | None) -> str:
    table = EMERGENCY_SELF_HARM if kind == "self_harm" else EMERGENCY_MEDICAL
    text = pick(table, language)
    if COORDINATOR_NOTIFICATION_LIVE:
        text += pick(COORDINATOR_ALERTED, language)
    return text


def handover_message(language: str | None) -> str:
    return pick(HANDOVER_LIVE if COORDINATOR_NOTIFICATION_LIVE else HANDOVER_NOT_LIVE, language)
