"""Main loop — nanoMuse-shaped, Wanees-built.

The shape follows the merge plan: ONE loop owns the turn (recall -> plan
-> tools through the gate -> delegate heavy work -> verify live -> reply
in Arabic -> deliver proactively). The loop itself is clean-room code in
this tree; it does not import nanoMuse or Hermes. Hermes is reached only
through the `delegate_hermes` tool (see delegate.py).

Turn contract (thin slice):
  1. recall memory for this user only (isolation enforced)
  2. route intent (study / schedule / find / delete / delegate / chat)
  3. every tool call goes through tools.call() — gate + isolation funnel
  4. heavy multi-step work goes to delegate_hermes with allowlist+budget
  5. LIVE VERIFICATION: re-check the claimed result exists before
     reporting "done" (file exists / job stored / summary covers sections)
  6. reply in Egyptian Arabic; drain the proactive outbox first
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta

from . import arabic, audit, config, delegate, gate, isolation, memory, outbox, scheduler, study, taint, tools
from .audit import Meter
from .bus import Bus
from .isolation import SessionContext

BUS = Bus()


class WaneesLoop:
    def __init__(self) -> None:
        gate.expire_pending_on_restart()  # pending cards never survive restart
        self.bus = BUS

    # -- public ---------------------------------------------------------
    def turn(self, ctx: SessionContext, text: str) -> dict:
        meter = Meter(task_id="turn", user_id=ctx.user_id)
        try:
            reply = self._route(ctx, text)
            proactive = outbox.deliver_all(ctx.user_id)
            if proactive:
                reply += "\n\n📬 " + "\n".join(d["text"] for d in proactive)
            audit.audit(ctx.user_id, "chat.message-done",
                        {"text": text[:200], "reply_chars": len(reply)})
            rec = meter.finish("done")
            return {"status": "ok", "reply": reply, "wall_ms": rec["wall_ms"]}
        except isolation.IsolationViolation as e:
            audit.audit(ctx.user_id, "isolation.violation", {"error": str(e)})
            meter.finish("blocked-isolation")
            return {"status": "blocked", "reply": arabic.ar("no_info")}
        except Exception as e:  # never leak internals to the user
            audit.audit(ctx.user_id, "chat.error", {"error": str(e)[:300]})
            meter.finish("error")
            return {"status": "error",
                    "reply": "حصلت مشكلة وأنا بشتغل على طلبك — هحاول تاني لو قلتلي."}

    # -- routing --------------------------------------------------------
    def _route(self, ctx: SessionContext, text: str) -> str:
        t = text.strip()
        facts = memory.recall(ctx, t)
        # Slice 2 — taint follows data: recalling a tainted fact re-taints
        # this conversation (persisted; survives restart).
        if facts:
            taint.recall_taints(ctx.user_id, ctx.session_id,
                                [f["key"] for f in facts])
        rules = [f["value"] for f in facts if f["key"].startswith("study:rule")]
        low = t.lower()

        if re.search(r"احذف|امسح|احذف الملف|delete", low):
            m = re.search(r"(?:احذف|امسح)\s+(?:الملف\s+)?(\S+)", t)
            rel = m.group(1) if m else "unknown"
            r = tools.call(ctx, "file_delete", rel=rel)
            return r.get("reply", "مستني موافقتك قبل الحذف.")

        if re.search(r"منبه|فكرني|صحيني|alarm|remind", low):
            return self._schedule(ctx, t)

        if re.search(r"دور على|فين |لاقي|ابحث عن|find", low):
            m = re.search(r"(?:دور على|فين|ابحث عن)\s+(.+)", t)
            pattern = (m.group(1).strip() if m else t)
            r = tools.call(ctx, "file_find", pattern=pattern,
                           root="/home/hatch/workspace/wanees-trials")
            if r["status"] == "ok":
                found = "\n".join("• " + p for p in r["matches"][:5])
                return f"لقيته ✔ {arabic.ar('live_proof')}\n{found}"
            return "دوّرت ومش لاقيه هنا — دوّرت في ملفات المشروع."

        if re.search(r"ملخص|لخص", low):
            return self._summary_from_material(ctx, t)

        if re.search(r"اشرح|شرح", low):
            return self._explain_from_material(ctx, t)

        if re.search(r"اسألني|سؤال سؤال|اختبرني", low):
            return self._quiz(ctx, t)

        if re.search(r"حفظني|حفّظني", low):
            return "قولّي اسم المركب وجوّاه إيه وبيعمل إيه والمميز فيه، وأنا أديك الخطاف اللازق."

        if re.search(r"انشر|ابعت|ابعت ل|publish|send", low):
            card = gate.request_approval(ctx, "external_send", {"text": t[:200]},
                                         "إرسال/نشر خارجي — محتاج موافقتك الأول")
            return gate.parked_reply(card)

        if re.search(r"شغل تقيل|مهمة تقيلة|نفذ|اعمل.*(فيديو|بحث|تقرير)", low):
            r = delegate.delegate_hermes(ctx, task=t)
            # Slice 2: delegation is Sentinel-gated inside delegate_hermes
            # — a parked/blocked/refused delegation is reported as-is,
            # never silently replaced by a fake result.
            if r.get("status") in ("parked", "blocked", "refused"):
                return r.get("resultText") or r.get("reply") or r.get("note", "")
            return f"{arabic.ar('heavy_ack')}\nنتيجة التفويض: {r['resultText']}"

        if re.search(r"المستخدم|مستخدم (أ|ب|تاني|آخر)|بتاع(ة)? (حد|شخص|مستخدم)", low):
            # Asking about ANOTHER user's data: explicit no-information refusal.
            return arabic.ar("no_info")

        # -- general chat: greetings + identity are deterministic, and must
        # win over memory recall (a "هاي" is a greeting, not a fact lookup).
        if self._is_greeting(low):
            return arabic.ar("greeting")
        if re.search(r"اسمك|انت مين|إنت مين|مين انت|عرف نفسك|عرفني بنفسك", low):
            return arabic.ar("identity")

        if facts:
            top = facts[0]
            return f"من اللي فاكره عنك: {top['value']}"
        # -- everything else: live-model chat. The hardcoded fallback is
        # a LAST resort only (model down / no key), never the main path.
        return self._chat(ctx, t)

    # -- general chat ---------------------------------------------------
    def _is_greeting(self, low: str) -> bool:
        """Whole-message greetings, or messages opening with a greeting word."""
        g = low.strip(" .!؟?،")
        if g in ("عامل ايه", "عامله ايه", "اخبارك", "ايه الاخبار",
                 "ازيك عامل ايه", "ازيك عامله ايه", "ازيك يا ونيس",
                 "عامل ايه يا ونيس"):
            return True
        return bool(re.match(
            r"^(هاي+|هلا+|اهلا|أهلا|سلام|السلام عليكم|صباح الخير|صباح النور|"
            r"مساء الخير|مساء النور|ازيك|إزيك)(\b|!|؟|\?|$)", g))

    def _chat(self, ctx: SessionContext, text: str) -> str:
        """General chat via the proven live-model path (delegate_hermes ->
        run_real -> Hermes venv AIAgent, NVIDIA first, OpenRouter fallback).
        Egyptian Arabic, short. Fallback only when the model truly fails."""
        delegate._load_dotenv()
        if not config.provider_configured():
            audit.audit(ctx.user_id, "chat.live-model-failed",
                        {"error_kind": "no_key"})
            return arabic.ar("not_understood")
        task = ("رد على رسالة المستخدم دي كمحادثة عادية بالعربي المصري "
                "البسيط، باختصار شديد (جملة أو اتنين بالكتير)، من غير أي "
                "تفاصيل تقنية ومن غير إنجليزي، ومن غير ما تذكر ملفات أو "
                "شغل — جاوب على السؤال بس: " + text)
        try:
            # gate_checked=True (live-switch fix, 2026-12-01): the chat-reply
            # delegation is the loop's own ANSWERING mechanism, not a
            # user-requested delegation — gating it parks every question on
            # an approval card and the bot never answers (caught by the
            # live-switch verification: fresh-user chat turn parked, 0 model
            # calls). User-requested heavy delegations still Sentinel-gate
            # via the heavy route; delete/send/publish still gate or refuse
            # upstream in _route and inside delegate_hermes (delete_intent
            # refusal + allowlist with no delete/send/publish/spend tools).
            r = delegate.delegate_hermes(ctx, task=task, budget_steps=10,
                                         gate_checked=True)
        except Exception as e:  # noqa: BLE001 — never let the model path kill the turn
            audit.audit(ctx.user_id, "chat.live-model-error",
                        {"error": str(e)[:200]})
            return arabic.ar("not_understood")
        if r.get("status") == "done" and r.get("resultText", "").strip():
            return r["resultText"].strip()
        if r.get("status") == "parked":
            # Slice 2: the delegation asked first — show the card, don't
            # fake an answer. Approving it (once, for the conversation)
            # lets the next message flow without a fresh card.
            return r.get("resultText") or r.get("reply") or arabic.ar("not_understood")
        audit.audit(ctx.user_id, "chat.live-model-failed",
                    {"status": r.get("status", ""),
                     "error_kind": r.get("error_kind", ""),
                     "provider": r.get("provider", "")})
        return arabic.ar("not_understood")

    # -- intents --------------------------------------------------------
    def _schedule(self, ctx: SessionContext, text: str) -> str:
        m = re.search(r"(\d{1,2})\s*(?::(\d{2}))?\s*(ص|م|صباحا|مساء)?", text)
        hour = int(m.group(1)) if m else 9
        minute = int(m.group(2)) if m and m.group(2) else 0
        now = datetime.now()
        run_at = now.replace(hour=hour % 24, minute=minute, second=0, microsecond=0)
        if run_at <= now:
            run_at = run_at + timedelta(days=1)  # never roll the day by +1 manually
        job = scheduler.schedule(ctx, "reminder", f"المنبه اللي طلبته: {text.strip()}",
                                 run_at.timestamp())
        # Live verification: the job row must exist before confirming.
        stored = [j for j in scheduler.list_jobs(ctx) if j["id"] == job["id"]]
        if not stored:
            return "ماقدرتش أثبّت المنبه — حاول تاني."
        when = run_at.strftime("%H:%M")
        return f"تمام، المنبه اتثبّت على الساعة {when} ✔ (اتأكدت إنه متسجّل)."

    def _summary_from_material(self, ctx: SessionContext, text: str) -> str:
        material = self._material(ctx)
        if not material:
            return ("مفيش محاضرة عندي ألخّص منها — ابعتلي نص المحاضرة أو الملف، "
                    "وأنا ألخّصهولك خطوة بخطوة من جوّاه بس.")
        return study.summarize(material)

    def _explain_from_material(self, ctx: SessionContext, text: str) -> str:
        material = self._material(ctx)
        topic = re.sub(r"اشرح(لي)?|شرح", "", text).strip() or "المحاضرة"
        if not material:
            return "مفيش محاضرة عندي — ابعتلي نصها وأنا أشرحهالك من جوّاها بس."
        return study.explain(material, topic)

    def _quiz(self, ctx: SessionContext, text: str) -> str:
        state_questions = [
            {"q": "إيه اللي بيميز الـ Glucose عن باقي الـ monosaccharides؟",
             "choices": ["فيه aldehyde group", "فيه ketone group", "مفيهوش كربون", "مش بيدوب في المية"],
             "answer": 0},
            {"q": "الـ Glycogen بيتخزن فين أساسًا؟",
             "choices": ["الكبد والعضلات", "العظم", "الجلد", "الدم بس"],
             "answer": 0},
        ]
        return study.start_quiz(ctx, state_questions)

    def _material(self, ctx: SessionContext) -> str:
        """The study material the user gave (stored as a fact)."""
        return memory.get_fact(ctx, "study:material") or ""
