"""Arabic locale pack — SillyTavern take (slice 6, AGPL-3.0 — REBUILD).

Source (verified on disk, read-only):
``~/workspace/wanees-trials/projects/SillyTavern-release/public/locales/ar-sa.json``
+ ``message-formatter.js`` — Arabic locale #3 in the sweep (H15 36/50).
Licence is AGPL-3.0: REBUILD the locale approach, NEVER copy
``ar-sa.json``. Every string below is written fresh for Wanees (our own
wording, our own keys); the file was used only as a checklist of WHICH
UI surfaces need Arabic strings (chat, approvals, settings, errors).

Honest limit (expanded list §D): no project proved true RTL layout —
that stays build-new, not part of this take. This pack is strings +
``dir`` metadata; the layout work is recorded as owed.
"""
from __future__ import annotations

LOCALE = "ar-SA"
DIRECTION = "rtl"

STRINGS: dict[str, str] = {
    # Chat
    "chat.title": "ونيس",
    "chat.placeholder": "اكتب رسالتك…",
    "chat.send": "إرسال",
    "chat.thinking": "بفكّر…",
    "chat.new": "محادثة جديدة",
    # Approvals (the card the user actually reads)
    "approval.title": "محتاج موافقتك",
    "approval.approve": "موافق",
    "approval.deny": "لأ",
    "approval.approve_once": "موافق مرة واحدة",
    "approval.approve_conversation": "موافق للمحادثة دي",
    "approval.expired": "الكارت ده انتهت صلاحيته — مش هيتنفذ",
    "approval.waiting": "مستني موافقتك قبل ما أعمل ده",
    # Scheduler / proactivity
    "reminder.set": "المنبه اتثبّت",
    "feed.morning": "صباح الخير — دي خلاصة الصبح",
    "quiet_hours": "وقت الهدوء — الرسايل اللي مش مستعجلة هتستنى للصبح",
    # Errors / limits
    "error.generic": "حصلت مشكلة وأنا بشتغل على طلبك — هحاول تاني لو قلتلي.",
    "error.quota": "وصلت لحد الاستخدام اليومي — هيتجدد بكرة.",
    "error.session_budget": "الميزانية بتاعة الجلسة دي خلصت — ابدأ جلسة جديدة أو اطلب تلخيص.",
    "error.no_info": "ماعنديش معلومات عن الموضوع ده.",
    # Goals
    "goals.title": "أهدافي",
    "goals.milestone_done": "خطوة خلصت",
    # Voice (phase-2, interface only)
    "voice.unavailable": "الصوت لسه مش متفعل — القرار بتاعه لسه متاخدش.",
}


def t(key: str) -> str:
    """Look up an Arabic UI string; the key itself when missing (never
    crash the UI on a missing string)."""
    return STRINGS.get(key, key)


def coverage() -> dict:
    return {"locale": LOCALE, "direction": DIRECTION,
            "strings": len(STRINGS),
            "rtl_layout": "NOT proven — build-new, owed (no project proved it)"}
