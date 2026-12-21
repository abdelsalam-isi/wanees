"""Unit tests for the 1 Dec defect fixes (merge staging only).

Fix 1 — auto-fallback trigger: a "done" result that IS an engine
auth/rate-limit error must be detected (_swallowed_engine_error), while a
legitimate answer that merely MENTIONS an error must not misfire.
Fix 2 — web-read token cap: the driver's _WebReadBudget truncates/stops
web reads at the budget with a clear note, and never strips the turn loop
(it only gates tool output; run_conversation keeps running).

Run: python3 -m unittest discover -s tests -v   (from merge/)
Stdlib unittest only. No provider keys, no live calls.
"""
import asyncio
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "wanees"))

from wanees import config, delegate  # noqa: E402
import _hermes_driver as driver  # noqa: E402  (merge/wanees/ on sys.path)


class TestSwallowedEngineError(unittest.TestCase):
    ERR_401 = ("NVIDIA NIM rejected your API key, so the model can't be "
               "reached.\n\nProvider said: HTTP 401: {\"status\": 401, "
               "\"detail\": \"Invalid JWT serialization: Missing dot "
               "delimiter(s)\"}")

    def test_401_zero_calls_is_auth_error(self):
        r = {"status": "done", "resultText": self.ERR_401,
             "usage": {"model_calls": 0}}
        self.assertEqual(delegate._swallowed_engine_error(r), "auth_error")
        self.assertEqual(driver._swallowed_engine_error(self.ERR_401, 0),
                         "auth_error")

    def test_rate_limit_zero_calls(self):
        r = {"status": "done",
             "resultText": "Rate limit exceeded: too many requests (429).",
             "usage": {"model_calls": 0}}
        self.assertEqual(delegate._swallowed_engine_error(r), "rate_limited")

    def test_error_status_is_not_swallowed(self):
        r = {"status": "error", "resultText": self.ERR_401,
             "usage": {"model_calls": 0}}
        self.assertEqual(delegate._swallowed_engine_error(r), "")

    def test_legit_answer_mentioning_401_does_not_misfire(self):
        # A real model answer (calls > 0) that discusses a 401, in the
        # middle of a longer reply about the task — must stay "done".
        text = ("الملخص: المشكلة كانت خطأ 401 Unauthorized من الـ API "
                "لما المفتاح كان غلط، والحل إنك تحدث المفتاح من الإعدادات، "
                "وبعدها الطلبات اشتغلت عادي والبيانات ظهرت كاملة في الجدول "
                "اللي تحت، والمبالغ والتواريخ كلها متطابقة مع الملف.")
        r = {"status": "done", "resultText": text,
             "usage": {"model_calls": 3}}
        self.assertEqual(delegate._swallowed_engine_error(r), "")
        self.assertEqual(driver._swallowed_engine_error(text, 3), "")

    def test_short_pure_error_after_calls_still_detected(self):
        text = "Provider said: HTTP 401 Unauthorized — invalid API key."
        r = {"status": "done", "resultText": text,
             "usage": {"model_calls": 1}}
        self.assertEqual(delegate._swallowed_engine_error(r), "auth_error")

    def test_plain_done_is_untouched(self):
        r = {"status": "done", "resultText": "تم، الملف جاهز.",
             "usage": {"model_calls": 2}}
        self.assertEqual(delegate._swallowed_engine_error(r), "")


class TestWebReadBudget(unittest.TestCase):
    def test_default_budget(self):
        self.assertEqual(config.WEB_READ_TOKEN_BUDGET, 30000)

    def test_search_stops_at_cap_with_note(self):
        budget = driver._WebReadBudget(10)  # 40 chars
        orig = lambda q, limit=5: json.dumps(
            {"success": True, "data": {"web": [{"title": "t", "url": "u",
                                                 "description": "x" * 100}]}},
            ensure_ascii=False)
        wrapped = budget.wrap_search(orig)
        first = json.loads(wrapped("query"))
        self.assertTrue(budget.capped)
        self.assertLessEqual(budget.tokens_est, 12)  # ~10-token budget, bounded overshoot
        self.assertLessEqual(
            len(first["data"]["web"][0]["description"]), 40 + len(budget.note()) + 5)
        self.assertIn("budget exhausted",
                      first["data"]["web"][0]["description"])
        second = json.loads(wrapped("another query"))
        self.assertEqual(second["data"]["web"], [])
        self.assertIn("budget exhausted", second["note"])

    def test_extract_truncates_content_with_note(self):
        budget = driver._WebReadBudget(10)  # 40 chars
        long_text = "word " * 100  # 500 chars

        async def orig(urls, format=None, char_limit=None):
            return json.dumps({"results": [{"url": "https://example.test",
                                            "title": "t", "content": long_text,
                                            "error": None}]},
                              ensure_ascii=False)

        out = json.loads(asyncio.run(budget.wrap_extract(orig)(["https://example.test"])))
        content = out["results"][0]["content"]
        self.assertLessEqual(len(content), 40 + len(budget.note()) + 10)
        self.assertIn("budget exhausted", content)
        self.assertTrue(budget.capped)
        # A further extract returns no content, only the note.
        out2 = json.loads(asyncio.run(
            budget.wrap_extract(orig)(["https://example.test"])))
        self.assertEqual(out2["results"], [])
        self.assertIn("budget exhausted", out2["note"])

    def test_small_reads_under_budget_pass_through(self):
        budget = driver._WebReadBudget(30000)
        orig = lambda q, limit=5: json.dumps(
            {"success": True, "data": {"web": []}}, ensure_ascii=False)
        self.assertIn("success", budget.wrap_search(orig)("q"))
        self.assertFalse(budget.capped)
        self.assertLess(budget.tokens_est, 100)  # ~9 tokens for the tiny payload


if __name__ == "__main__":
    unittest.main()
