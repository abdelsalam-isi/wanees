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
from pathlib import Path
from datetime import datetime, timedelta

from . import arabic, audit, capabilities, config, delegate, gate, isolation, memory, outbox, scheduler, study, taint, tools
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
        # Next batch: WhatsApp/dashboard card replies («موافق»/«لأ») decide
        # a pending Sentinel card before any other routing. No pending
        # card -> falls through to normal chat.
        try:
            from . import card_replies
            _fn = getattr(card_replies, "handle_card_reply", None)
            card_r = _fn(ctx, t) if _fn else None
            if card_r is not None:
                return card_r["reply"]
        except ImportError:
            pass
        # Next batch: memory-conflict resolution replies («خلي الجديد»).
        try:
            from . import memory_conflicts
            _fn = getattr(memory_conflicts, "handle_conflict_reply", None)
            conf_r = _fn(ctx, t) if _fn else None
            if conf_r is not None:
                return conf_r
        except ImportError:
            pass
        # Next batch: goal commands (create/update/query via chat).
        try:
            from . import goals as goals_mod
            _fn = getattr(goals_mod, "handle_goal_command", None)
            goal_r = _fn(ctx, t) if _fn else None
            if goal_r is not None:
                return goal_r
        except ImportError:
            pass
        # Core (1 Dec): Muse-style orchestration + initiation-first.
        # «مين شغال على إيه؟» reads the live worker ledger; mute commands
        # set proactive preferences; a heavy multi-part task is distributed
        # to parallel workers and the loop answers immediately (completions
        # arrive unprompted via the outbox).
        try:
            from . import orchestrator, proactive
            _m = re.search(r"(?:اسكت عن|متكلمنيش عن|ما تكلمنيش عن)\s+(.+)", t)
            if _m:
                topic = _m.group(1).strip(" .!؟")
                proactive.mute(ctx, topic)
                return f"تمام، هسكت عن «{topic}» ومش هبعتلك عنه من نفسي."
            _m = re.search(r"(?:كلمّني عن|كلمني عن)\s+(.+?)\s+(?:تاني|تانى)", t)
            if _m:
                topic = _m.group(1).strip(" .!؟")
                proactive.unmute(ctx, topic)
                return f"تمام، هرجع أكلمك عن «{topic}» لما يكون فيه جديد يستاهل."
            status_r = orchestrator.handle_status_query(ctx, t)
            if status_r is not None:
                return status_r
            if orchestrator.is_heavy(t):
                specs = orchestrator.decompose(t)
                run_id = orchestrator.run_task(ctx, t)
                return (f"تمام، ده شغل تقيل فوزعته على {len(specs)} عامل "
                        f"يشتغلوا بالتوازي (رقم الشغلانة {run_id}). "
                        f"هبعتلك النتيجة أول ما تخلص، ولو عاوز تعرف مين شغال "
                        f"على إيه اسألني في أي وقت.")
        except ImportError:
            pass
        facts = memory.recall(ctx, t)
        # Slice 2 — taint follows data: recalling a tainted fact re-taints
        # this conversation (persisted; survives restart).
        if facts:
            taint.recall_taints(ctx.user_id, ctx.session_id,
                                [f["key"] for f in facts])
        rules = [f["value"] for f in facts if f["key"].startswith("study:rule")]
        low = t.lower()

        if re.search(r"احذف|امسح|احذف الملف|delete", low):
            # (?:ال)?ملف — «احذف ملف X» and «احذف الملف X» both name X;
            # the old ال?ملف required the alef and captured «ملف» itself
            # as the filename (caught by the Slice 3 phone proof).
            m = re.search(r"(?:احذف|امسح)\s+(?:(?:ال)?ملف\s+)?(\S+)", t)
            rel = m.group(1) if m else "unknown"
            r = tools.call(ctx, "file_delete", rel=rel)
            return r.get("reply", "مستني موافقتك قبل الحذف.")

        # Slice 3.5: phone capabilities — the brain knows the app map
        # and drives it (contacts, SMS, alarms, screens, app launch).
        # Placed before scheduler/find/external_send so «ابعت رسالة
        # لفلان» reaches the phone's sms.send, not the unsupported
        # external_send stub.
        device_r = self._route_device(ctx, t, low)
        if device_r is not None:
            return device_r

        # A time correction right after a reminder was set («كمان 5 دقايق
        # مش الساعه 5») must replace that job — never fall through to chat,
        # where the model would verbally agree without changing anything.
        if scheduler.is_time_correction(t) and \
                scheduler.latest_pending(ctx, within_seconds=1800):
            return self._schedule(ctx, t, replace=True)

        if re.search(r"منبه|فكرني|صحيني|alarm|remind", low):
            return self._schedule(ctx, t)

        # File tasks (owner live test 2026-12-01): a request naming files
        # or asking to build/merge a file must take the TOOL path — find
        # the files in the user's sandbox, extract, build, verify. Before
        # this route existed such requests fell to general chat, whose
        # prompt forbids mentioning files, so Wanees answered "files not
        # found" without ever searching.
        _named = re.findall(r"[\w.\-]+\.(?:pdf|md|html?|docx|xlsx|txt)",
                            t, re.I)
        if _named or re.search(
                r"(اعمل|اجمع|ادمج|جهز|كون).{0,40}(pdf|ملف)|ملف مجمع|اجمع.*ملفات",
                low):
            return self._file_task(ctx, t, _named)

        if re.search(r"دور على|فين |لاقي|ابحث عن|find", low):
            m = re.search(r"(?:دور على|فين|ابحث عن)\s+(.+)", t)
            pattern = (m.group(1).strip() if m else t)
            r = tools.call(ctx, "file_find", pattern=pattern)
            if r["status"] != "ok":
                r = tools.call(ctx, "file_find", pattern=pattern,
                               root="/home/hatch/workspace/wanees-trials")
            if r["status"] == "ok":
                found = "\n".join("• " + p for p in r["matches"][:5])
                return f"لقيته ✔ {arabic.ar('live_proof')}\n{found}"
            return "دوّرت ومش لاقيه — دوّرت في ملفاتك وملفات المشروع."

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

    # -- phone capabilities (Slice 3.5) -----------------------------------
    _ARG_SYNONYMS = {
        "recipient": ("to", "recipient", "name", "phone", "number", "contact"),
        "text": ("text", "body", "message", "content"),
        "query": ("query", "name", "search", "q", "contact"),
        "time": ("time", "at", "when", "hour", "datetime"),
        "app": ("app", "name", "package", "target", "app_name"),
        "label": ("label", "title", "name"),
    }

    def _build_device_args(self, cap: dict, extracted: dict) -> dict:
        """Map extracted values onto the capability's declared params."""
        args: dict = {}
        params = cap.get("params") or []
        if not params:
            return {k: v for k, v in extracted.items() if v}
        for p in params:
            name = p["name"]
            for slot, synonyms in self._ARG_SYNONYMS.items():
                if name in synonyms and extracted.get(slot):
                    args[name] = extracted[slot]
                    break
            if name not in args and extracted.get(name):
                args[name] = extracted[name]
        return args

    def _device_call(self, ctx: SessionContext, tool_id: str,
                     extracted: dict) -> str:
        _rec, cap = capabilities.registry().find_capability(
            ctx.user_id, tool_id)
        args = self._build_device_args(cap, extracted) if cap else {}
        r = tools.call(ctx, "device_tool", tool_id=tool_id, args=args)
        return r.get("reply", "حصلت مشكلة وأنا بنفذ على الموبايل.")

    def _route_device(self, ctx: SessionContext, t: str,
                      low: str) -> str | None:
        reg = capabilities.registry()

        # «تقدر تعمل إيه على موبايلي؟» — answer from the registry
        if re.search(r"(تقدر|تعرف|ممكن)\s+(تعمل|تعمل ايه|تعمل إيه|تعمل ايه)"
                     r".{0,30}(موبايل|تليفون|فون|التطبيق)", low) or \
                re.search(r"قدرات\s+(الموبايل|موبايلي|التطبيق|التليفون)", low) or \
                re.search(r"(ايه|إيه)\s+اللي\s+تقدر\s+تعمله\s+على", low) or \
                "what can you do on my phone" in low or \
                "app capabilities" in low or "phone capabilities" in low:
            r = tools.call(ctx, "app_capabilities")
            return r.get("summary_ar") or reg.summary_ar(ctx.user_id)

        # literal capability id («نفذ contacts.read query=أحمد»)
        for rec in reg.devices(ctx.user_id):
            for cap in rec.get("capabilities") or []:
                if cap["id"] in t:
                    pairs = dict(re.findall(r"(\w+)=([^\s]+)", t))
                    return self._device_call(ctx, cap["id"], pairs)

        # SMS from the phone: «ابعت رسالة لأحمد: أهلا بيك»
        m = re.search(
            r"(?:ابعت|ابعث|ارسل|أرسل)\s+(?:رسالة|رساله|sms|مسج)\s+"
            r"(?:ل|إلى|الى)?\s*([^:：]+?)\s*[:：]\s*(.+)", t)
        if m:
            return self._device_call(ctx, "sms.send", {
                "recipient": m.group(1).strip(" ."),
                "text": m.group(2).strip()})
        m = re.search(
            r"(?:ابعت|ابعث|ارسل|أرسل)\s+(?:رسالة|رساله|sms|مسج)\s+"
            r"(?:ل|إلى|الى)\s+(.+?)\s+(?:تقول|مكتوب فيها|نصها)\s+(.+)", t)
        if m:
            return self._device_call(ctx, "sms.send", {
                "recipient": m.group(1).strip(" ."),
                "text": m.group(2).strip()})

        # phone alarm: «حط منبه على الموبايل الساعة 7»
        if re.search(r"منبه|alarm", low) and \
                re.search(r"موبايل|تليفون|فون|التطبيق", low):
            parsed = scheduler.parse_when(t)
            if parsed is None:
                return ("أحط المنبه على موبايلك الساعة كام؟ قولي زي "
                        "«الساعة 7» وأنا أظبطه.")
            run_at, _desc = parsed
            when = datetime.fromtimestamp(run_at, scheduler.CAIRO)
            label = scheduler.reminder_body(t)
            label = re.sub(r"^(?:تذكير:\s*)?", "", label)
            label = " ".join(
                w for w in label.split()
                if w.strip(" :،") not in (
                    "حط", "حطي", "ظبط", "منبه", "على", "الموبايل",
                    "التليفون", "الفون", "موبايلي")).strip(" :،")
            return self._device_call(ctx, "alarm.set", {
                "time": when.strftime("%H:%M"),
                "label": label})

        # contacts: «دور على أحمد في جهات الاتصال» / «رقم أحمد»
        if re.search(r"جهات الاتصال|كونتاكت|contacts", low):
            m = re.search(
                r"(?:دور على|ابحث عن|هات|جيب)\s+(.+?)\s+في\s+"
                r"(?:جهات الاتصال|الكونتاكت)", t)
            query = m.group(1).strip() if m else ""
            return self._device_call(ctx, "contacts.read",
                                     {"query": query})
        m = re.search(r"(?:رقم|تليفون)\s+(.+?)(?:\s+ايه|\s+إيه|\?|؟|$)", t)
        if m and re.search(r"رقم|تليفون", low) and \
                reg.find_capability(ctx.user_id, "contacts.read")[1]:
            return self._device_call(ctx, "contacts.read",
                                     {"query": m.group(1).strip(" .؟?")})

        # open a screen: «افتح شاشة الإعدادات»
        rec, screen = reg.find_screen_by_text(ctx.user_id, t)
        if screen and re.search(r"افتح|روح|وديني|ادخل|شاشة", low):
            r = tools.call(ctx, "open_screen", screen_id=screen["id"])
            return r.get("reply", "حصلت مشكلة وأنا بفتح الشاشة.")
        if re.search(r"(افتح|روح|ادخل)\s+شاشة\s+(.+)", t):
            name = re.search(r"(?:افتح|روح|ادخل)\s+شاشة\s+(.+)", t).group(1)
            r = tools.call(ctx, "open_screen",
                           screen_id=name.strip(" ."))
            return r.get("reply", "حصلت مشكلة وأنا بفتح الشاشة.")

        # launch an app: «افتح تطبيق واتساب» / «شغل واتساب»
        m = re.search(r"(?:افتح|شغل|شغّل)\s+(?:تطبيق|برنامج)\s+(.+)", t)
        if m:
            return self._device_call(ctx, "app.launch",
                                     {"app": m.group(1).strip(" .")})
        m = re.search(r"^(?:افتح|شغل|شغّل)\s+(\S+)\s*$", t.strip())
        if m and reg.find_capability(ctx.user_id, "app.launch")[1]:
            return self._device_call(ctx, "app.launch",
                                     {"app": m.group(1).strip(" .")})

        # capability named in Arabic: «اعمل <name_ar>»
        for rec in reg.devices(ctx.user_id):
            for cap in rec.get("capabilities") or []:
                name = cap.get("name_ar") or ""
                if name and name in t and re.search(
                        r"اعمل|نفذ|شغل|افتح|هات|ابعت|حط|جيب", low):
                    return self._device_call(ctx, cap["id"], {})
        return None

    # -- file tasks ------------------------------------------------------
    def _file_task(self, ctx: SessionContext, t: str, named: list) -> str:
        """Build one combined PDF from the user's own sandbox files.

        Tool path: file_find per named file (sandbox only) -> make_pdf
        (extract + render + verify inside the tool) -> file_find to
        confirm the output landed. Reports the tool count it used.
        """
        sandbox = isolation.user_workspace(ctx)
        used = 0
        found: list[str] = []
        if named:
            for name in named:
                r = tools.call(ctx, "file_find", pattern=name)
                used += 1
                for match in r.get("matches", []):
                    if match.rsplit("/", 1)[-1].lower() == name.lower():
                        found.append(str(
                            Path(match).relative_to(
                                sandbox.resolve())))
                        break
        else:
            r = tools.call(ctx, "file_find", pattern="")
            used += 1
            for match in r.get("matches", []):
                if re.search(r"\.(pdf|md|html?|docx|xlsx|txt)$",
                             match, re.I):
                    found.append(str(Path(match).relative_to(
                        sandbox.resolve())))
        if not found:
            have = ", ".join(sorted(
                p.name for p in sandbox.iterdir() if p.is_file())[:8])
            return ("دوّرت في ملفاتك ومش لاقي الملفات دي. "
                    f"اللي موجود عندي دلوقتي: {have or 'مفيش ملفات'}. "
                    "ارفع الملفات أو قولّي أسماءها بالظبط وأنا أعملها.")
        topic = "الكربوهيدرات" if "كربوهيدرات" in t else "المذاكرة"
        output = "carbohydrates-combined.pdf" if topic == "الكربوهيدرات" \
            else "combined-study.pdf"
        r = tools.call(ctx, "make_pdf", sources=found, output=output,
                       title=f"{topic} — ملف مجمع للمذاكرة")
        used += 1
        if r.get("status") != "ok":
            return r.get("reply", "حصلت مشكلة وأنا بعمل الملف.")
        v = tools.call(ctx, "file_find", pattern=output)
        used += 1
        verified = v.get("status") == "ok"
        srcs = "، ".join(s["name"] for s in r.get("sources", []))
        return (f"خلصت ✔ عملت ملف PDF واحد مجمع: {output} "
                f"({r.get('pages')} صفحة) من {len(found)} ملفات: {srcs}. "
                f"استخدمت {used} أدوات: دورت على الملفات ولقيتها، "
                "استخرجت نص كل ملف، جمعتها في ملف واحد منظم للمذاكرة، "
                + ("واتأكدت إن الملف موجود وسليم." if verified
                   else "بس التحقق الأخير ما أكدش وجوده، هبص عليه تاني.")
                + " الملف جاهز في ملفاتك.")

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
                "شغل — جاوب على السؤال بس: " + text
                + "\n\n[معلومة داخلية عن قدرات موبايل المستخدم، جاوب "
                  "منها بدقة لو سأل عن الموبايل، وما تدعيش تنفيذ أي "
                  "إجراء على الموبايل بنفسك:\n"
                + capabilities.registry().context_block(ctx.user_id)
                + "]")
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
    def _schedule(self, ctx: SessionContext, text: str,
                  replace: bool = False) -> str:
        # Relative («كمان 5 دقايق») and clock («الساعة 5») times on the
        # Cairo clock — scheduler.parse_when refuses to guess (owner bug
        # 1 Dec 2026: «كمان 5 دقايق» was stored as 05:00 tomorrow).
        parsed = scheduler.parse_when(text)
        if parsed is None:
            return ("أفكرك إمتى بالظبط؟ قولي زي: «كمان 5 دقايق» "
                    "أو «الساعة 5» وأنا أثبّته على طول.")
        run_at, desc = parsed
        old = scheduler.latest_pending(ctx, within_seconds=1800) if replace else None
        if old:
            scheduler.cancel(ctx, old["id"])
        job = scheduler.schedule(ctx, "reminder",
                                 scheduler.reminder_body(text), run_at)
        # Live verification: the job row must exist before confirming.
        stored = [j for j in scheduler.list_jobs(ctx) if j["id"] == job["id"]]
        if not stored:
            return "ماقدرتش أثبّت المنبه — حاول تاني."
        when = datetime.fromtimestamp(run_at, scheduler.CAIRO).strftime("%H:%M")
        tail = "" if desc.startswith("الساعة") else f" (الساعة {when})"
        if old:
            return f"تمام، عدّلت المنبه — هفكرك {desc}{tail} ✔"
        return f"تمام، هفكرك {desc}{tail} ✔ (اتأكدت إنه متسجّل)."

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
