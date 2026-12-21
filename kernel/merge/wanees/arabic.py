"""Arabic-first responses — Egyptian dialect, plain simple words.

Rule: every user-facing reply is Egyptian Arabic unless the user asks
otherwise. English terms stay verbatim inside study explanations.
No English results in chat.
"""
from __future__ import annotations

T = {
    "greeting": "أهلاً عبدالسلام، أنا ونيس. قولّي أعملك إيه؟",
    "identity": "أنا ونيس، مساعدك الشخصي. قولّي أعملك إيه؟",
    "not_understood": "مفهمتش قصدك بالظبط — ممكن توضحلي بجملة بسيطة؟",
    "done": "خلصت ✔",
    "heavy_ack": "تمام، دي شغلانة تقيلة — بدأت فيها وهبلّغك أول ما تخلص.",
    "no_info": "ماعنديش معلومات عن الموضوع ده.",
    "live_proof": "واتأكدت منها بنفسي دلوقتي (الدليل تحت).",
}


def ar(key: str) -> str:
    return T.get(key, key)
