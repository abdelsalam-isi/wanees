"""Unit tests for Wanees merge slice 4 (proactivity). Stdlib unittest only.

Run: python3 -m unittest discover -s tests -v   (from merge/)

Covers (no live model, no network):
- H2: a routine fires on time and delivers (schedule -> tick -> outbox).
- Feed batch 08:00: schedule_feed_batch lands at 08:00; run_feed_routine
  enqueues the morning batch.
- Quiet hours: a feed_batch due at 02:00 stays pending until morning;
  an explicit user reminder due at 02:00 still fires.
"""
import datetime as dt
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import outbox, scheduler  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402

A = SessionContext(user_id="slice4-test-user", session_id="s-slice4")


def _at(hour: int, minute: int = 0) -> float:
    now = dt.datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0)
    return now.timestamp()


class TestH2RoutineFires(unittest.TestCase):
    def test_routine_fires_and_delivers(self):
        job = scheduler.schedule(A, "reminder", "روتين اختبار H2", time.time() - 1)
        fired = scheduler.tick()
        self.assertTrue(any(f["id"] == job["id"] for f in fired))
        pending = outbox.pending(A.user_id)
        self.assertTrue(any("روتين اختبار H2" in d["text"] for d in pending))
        delivered = outbox.deliver_all(A.user_id)
        self.assertTrue(any("روتين اختبار H2" in d["text"] for d in delivered))


class TestFeedBatch(unittest.TestCase):
    def test_feed_batch_scheduled_at_0800(self):
        job = scheduler.schedule_feed_batch(A, day_epoch=_at(6, 0))
        when = dt.datetime.fromtimestamp(job["run_at"])
        self.assertEqual((when.hour, when.minute), (8, 0))
        self.assertEqual(job["kind"], "feed_batch")

    def test_feed_routine_enqueues_batch(self):
        res = scheduler.run_feed_routine(A)
        self.assertEqual(res["status"], "ok")
        self.assertTrue(any("الخلاصة الصباحية" in d["text"]
                            for d in outbox.pending(A.user_id)))
        outbox.deliver_all(A.user_id)


class TestQuietHours(unittest.TestCase):
    def test_feed_batch_deferred_at_night_reminder_fires(self):
        night = _at(2, 0)
        feed = scheduler.schedule(A, "feed_batch", "خلاصة ليلية", night - 60)
        rem = scheduler.schedule(A, "reminder", "منبه ليلي", night - 60)
        fired = scheduler.tick(now=night)
        ids = [f["id"] for f in fired]
        self.assertNotIn(feed["id"], ids)
        self.assertIn(rem["id"], ids)
        # The feed job is still pending for the morning.
        still = [j for j in scheduler.list_jobs(A, status="pending")
                 if j["id"] == feed["id"]]
        self.assertEqual(len(still), 1)
        # Morning: it fires.
        morning = _at(8, 30)
        fired2 = scheduler.tick(now=morning)
        self.assertIn(feed["id"], [f["id"] for f in fired2])
        outbox.deliver_all(A.user_id)


if __name__ == "__main__":
    unittest.main()
