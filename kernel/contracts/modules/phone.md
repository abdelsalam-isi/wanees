# phone

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Device connection (ADB/HDC/XCTest) → grounded action (tap/type/swipe/launch by
screenshot + element) → observe (screenshot) → replan.

## Source #1

**android_world** — `android_world_controller.py` + `adb_utils.py` (116 benchmark
tasks); H59 38/50; Apache-2.0, CODE.

**No live-proven phone control exists anywhere** — no Android device/emulator was
available; every H59 is PENDING-LIVE.

## Owns

Device connection, grounded action, observe, replan.

## Talks to (via kernel)

Real device/emulator, perceive–act loop.

## Never owns

Chat, approvals, scheduling.

## Interface

- Tools: `phone.launch` / `phone.tap` / `phone.type`
- Topics: `phone.screen-observed`, `phone.action-done`
