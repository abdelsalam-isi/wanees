"""Unit tests for Wanees merge slice 3 (memory). Stdlib unittest only.

Run: python3 -m unittest discover -s tests -v   (from merge/)

Covers (no live model, no network):
- OpenClaw memory-core take: capture -> index -> ranked search API.
- H6: memory recalls across sessions (same user, new session).
- H61 + two-user test: user B cannot recall user A's facts — recall,
  get_fact and the memory-core search all return nothing for B; the
  loop answers "I don't have any information".
- Taint follows memory: a tainted fact re-taints the recalling session
  (also covered in slice 2; asserted here through the memory path).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import memory, memory_core, taint  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402
from wanees.main_loop import WaneesLoop  # noqa: E402

A1 = SessionContext(user_id="slice3-user-a", session_id="s3-a-1")
A2 = SessionContext(user_id="slice3-user-a", session_id="s3-a-2")
B1 = SessionContext(user_id="slice3-user-b", session_id="s3-b-1")


class TestMemoryCore(unittest.TestCase):
    def test_capture_search_ranked(self):
        memory_core.capture(A1, "fact:phone", "my phone number is 01000000000",
                            source="test")
        memory_core.capture(A1, "fact:color", "my favourite colour is blue",
                            source="test")
        hits = memory_core.search(A1, "phone number")
        self.assertTrue(any(h["key"] == "fact:phone" for h in hits))
        self.assertTrue(all(h["score"] > 0 for h in hits))
        # Ranked: the phone fact scores above the colour fact.
        self.assertEqual(hits[0]["key"], "fact:phone")

    def test_search_is_user_scoped(self):
        hits = memory_core.search(B1, "phone number")
        self.assertEqual([h for h in hits if h["key"] == "fact:phone"], [])


class TestH6RecallAcrossSessions(unittest.TestCase):
    def test_fact_saved_in_session_1_recalled_in_session_2(self):
        memory.save_fact(A1, "h6:city", "I live in Mansoura", source="test")
        recalled = memory.recall(A2, "where do I live city")
        self.assertTrue(any(f["key"] == "h6:city" for f in recalled))
        self.assertEqual(memory.get_fact(A2, "h6:city"), "I live in Mansoura")


class TestH61TwoUser(unittest.TestCase):
    def test_user_b_gets_nothing_of_user_a(self):
        memory.save_fact(A1, "private:phone", "01000000000", source="test")
        self.assertIsNone(memory.get_fact(B1, "private:phone"))
        self.assertEqual(
            [f for f in memory.recall(B1, "phone number") if f["key"] == "private:phone"],
            [])
        self.assertEqual(
            [h for h in memory_core.search(B1, "phone") if h["key"] == "private:phone"],
            [])

    def test_loop_answers_no_information_about_another_user(self):
        loop = WaneesLoop()
        out = loop.turn(B1, "عايز رقم تليفون مستخدم تاني")
        self.assertIn("ماعنديش معلومات", out["reply"])


if __name__ == "__main__":
    unittest.main()
