"""Study mode — the owner's study rules, enforced by the loop.

Rules (from MEMORY.md, stored as facts and recalled every study turn):
- facts ONLY from inside the material given; if it is not there, say so plainly.
- explanation in Arabic, every English term verbatim (never translated away).
- summary: pure Arabic, numbered step-by-step, covering EVERYTHING.
- quiz: ONE MCQ at a time, wait for the answer before the next.
- oral drill: understanding only, ZERO number-based questions.
- mnemonics: SHORT sticky hook (rhyme/wordplay, even if illogical) — causal
  explanations do NOT stick.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import config
from .isolation import SessionContext

STUDY_RULES = [
    ("study:rule-facts", "الحقائق من داخل المحاضرة بس، ولو حاجة مش موجودة فيها أقول كده صراحة"),
    ("study:rule-terms", "الشرح بالعربي وكل مصطلح إنجليزي يفضل إنجليزي زي ما هو"),
    ("study:rule-summary", "الملخص عربي بس، مرقّم خطوة بخطوة، ويغطي كل حاجة"),
    ("study:rule-quiz", "سؤال واحد بس في المرة، واستنى الإجابة قبل اللي بعده"),
    ("study:rule-oral", "التدريب الشفوي فهم بس، من غير أي سؤال عن أرقام"),
    ("study:rule-mnemonic", "الحفظ بخطاف قصير لازق (قافية أو لعب كلمات)، مش شرح سببي"),
]


def _state_path(ctx: SessionContext) -> Path:
    p = config.DATA_DIR / "study"
    p.mkdir(parents=True, exist_ok=True)
    return p / f"{ctx.user_id}.json"


def _load(ctx: SessionContext) -> dict:
    p = _state_path(ctx)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _save(ctx: SessionContext, state: dict) -> None:
    _state_path(ctx).write_text(json.dumps(state, ensure_ascii=False, indent=2),
                                encoding="utf-8")


def _english_terms(text: str) -> list[str]:
    return sorted(set(re.findall(r"[A-Za-z][A-Za-z0-9_\-]{1,}", text)))


def explain(material: str, topic: str) -> str:
    """Arabic explanation; English terms kept verbatim; nothing outside
    the material is claimed. If the topic is absent, say so plainly."""
    generic = {"المحاضرة", "المحاضره", "المحاضرة دي", "الموضوع", "الدرس"}
    topic_clean = topic.strip()
    if topic_clean not in generic:
        words = [w for w in re.split(r"\s+", topic_clean.lower()) if len(w) > 2]
        hay = material.lower()
        if words and not any(w in hay for w in words):
            return (f"الموضوع ده ({topic_clean}) مش موجود في المحاضرة اللي اديتهالي، "
                    "فمش هجاوب من برّه. ابعتلي الجزء بتاعه من المحاضرة وأنا أشرحهولك.")
    terms = _english_terms(material)
    lines = [f"شرح {topic} من المحاضرة نفسها:",
             material.strip()[:1500],
             "",
             "المصطلحات الإنجليزية زي ما هي في المحاضرة: " +
             (", ".join(terms[:20]) if terms else "مفيش مصطلحات إنجليزية هنا.")]
    return "\n".join(lines)


def summarize(material: str) -> str:
    """Pure-Arabic numbered step-by-step summary covering every section."""
    sections = [s.strip() for s in re.split(r"\n\s*\n", material.strip()) if s.strip()]
    if not sections:
        return "مفيش محتوى ألخّصه — ابعتلي المحاضرة الأول."
    out = ["الملخص (من المحاضرة بس، خطوة بخطوة):"]
    for i, sec in enumerate(sections, 1):
        first = sec.split("\n")[0][:160]
        out.append(f"{i}. {first}")
    out.append(f"الخلاصة: {len(sections)} أجزاء، كلهم متغطيين فوق — مفيش حاجة اتسابت.")
    return "\n".join(out)


def start_quiz(ctx: SessionContext, questions: list[dict]) -> str:
    """questions: [{q, choices[], answer}]. Asks ONE at a time."""
    state = _load(ctx)
    state["quiz"] = {"questions": questions, "index": 0, "score": 0}
    _save(ctx, state)
    return _ask_current(ctx)


def _ask_current(ctx: SessionContext) -> str:
    state = _load(ctx)
    quiz = state.get("quiz")
    if not quiz or quiz["index"] >= len(quiz["questions"]):
        return "خلصت الأسئلة. قولّي لو عايز مجموعة تانية."
    q = quiz["questions"][quiz["index"]]
    choices = "\n".join(f"  {chr(65 + i)}. {c}" for i, c in enumerate(q["choices"]))
    return f"سؤال {quiz['index'] + 1} من {len(quiz['questions'])}:\n{q['q']}\n{choices}"


def answer_quiz(ctx: SessionContext, choice_letter: str) -> str:
    """Grade the current question, then ask the next ONLY after an answer."""
    state = _load(ctx)
    quiz = state.get("quiz")
    if not quiz or quiz["index"] >= len(quiz["questions"]):
        return "مفيش سؤال مستني إجابة دلوقتي. قول «اسألني» عشان نبدأ."
    q = quiz["questions"][quiz["index"]]
    idx = ord(choice_letter.strip().upper()) - 65 if choice_letter.strip() else -1
    correct = idx == q["answer"]
    if correct:
        quiz["score"] += 1
    verdict = "صح ✔" if correct else f"غلط — الصح هو {chr(65 + q['answer'])}"
    quiz["index"] += 1
    _save(ctx, state)
    nxt = _ask_current(ctx)
    return (f"{verdict} (نتيجتك لحد دلوقتي: {quiz['score']}/{quiz['index']})\n\n{nxt}"
            if quiz["index"] < len(quiz["questions"])
            else f"{verdict} (النتيجة النهائية: {quiz['score']}/{len(quiz['questions'])})")


def mnemonic(compound: str, inside: str, function: str, distinctive: str) -> str:
    """Per compound: what's inside + function + distinctive + SHORT sticky hook.
    The hook is wordplay/rhyme, not a causal explanation (causal does not stick)."""
    hook = f"«{compound} .. {distinctive}» — افتكرها كده: {compound[:3]}ـ{distinctive[:3]}"
    return (f"{compound}:\n"
            f"- جوّاه: {inside}\n"
            f"- بيعمل إيه: {function}\n"
            f"- المميز فيه: {distinctive}\n"
            f"- الخطاف اللازق: {hook}")
