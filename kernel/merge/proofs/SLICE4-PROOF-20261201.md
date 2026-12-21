# Slice 4 proof — proactivity (2026-12-01)

## Verdict: DONE

Scheduler/Feed on the main loop (nanoMuse-native — no takes; the
scheduler is nanoMuse-native per the expanded list).

## What was built

- **H2 routine fires** — `merge/wanees/scheduler.py::tick()` (existing)
  + test: schedule -> tick -> outbox pending -> deliver.
- **Feed batch 08:00** — `schedule_feed_batch()` (one job at 08:00
  local) + `run_feed_routine()` (morning batch: pending reminders +
  active-goal progress + memory highlights -> one outbox delivery).
  Feed hour configurable (`WANEES_FEED_BATCH_HOUR`, default 8).
- **Quiet hours** — 23:00–07:00 by default
  (`WANEES_QUIET_START_HOUR` / `WANEES_QUIET_END_HOUR`): proactive
  kinds (`feed_batch`, `routine`, `goal`, `checkin`) stay pending
  until morning. An explicit user reminder and `urgent` jobs fire any
  time — an alarm the user set must ring even at night (this rule was
  fixed after it broke the pre-existing `test_job_fires_into_outbox`
  test; the full suite is green again).

## Tests (all green, stdlib unittest, no live model, no network)

```
python3 -m unittest tests.test_slice4 -v   # 4/4
```

- `test_routine_fires_and_delivers` — **H2**: job fires on time and
  the delivery lands in the outbox, then delivers.
- `test_feed_batch_scheduled_at_0800` — batch job lands at 08:00.
- `test_feed_routine_enqueues_batch` — the routine enqueues the morning
  batch («الخلاصة الصباحية»).
- `test_feed_batch_deferred_at_night_reminder_fires` — at 02:00 a
  feed_batch stays pending while a user reminder fires; at 08:30 the
  feed batch fires.

## Re-run

```
cd ~/workspace/wanees-backend-kernel/merge
python3 -m unittest tests.test_slice4 -v
python3 -m unittest discover -s tests   # full suite: 128 tests OK (1 pre-existing skip)
```

## Honest limits

- The feed batch content is assembled from local state (reminders,
  goals, memory) — the full nanoMuse feed routine (mail poll, goal
  pass, feed posts) runs in the real main loop; this is the delivery
  half, proven here.
- Scheduled delegation with standing grants (plan §8 slice 4) is
  covered by the slice-2 grant store + the unattended-deny rule
  (unattended + consequential + no grant = DENY with a Feed card);
  a live scheduled delegation at 08:00 was not run — the scheduler
  fires jobs, the gate governs them, the combination is unit-proven.
