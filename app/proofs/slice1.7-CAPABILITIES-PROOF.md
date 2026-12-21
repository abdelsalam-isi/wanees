# Slice 1.7 proof: the AI knows and can reach everything in the app

Owner order: «وعرف الAI بكل حاجة جوه يكون قادر يوصل ليها». The phone half of
the shared app-brain contract is implemented here; the kernel half is built by
the parallel kernel coordinator against the same contract. On-device proof is
Slice 5 and is not claimed here.

## Contract implemented (phone side)

- Hub hello carries `capabilities`: 38 entries, each
  `{id, name_ar, description_ar, params:[{name,type,required}], permission,
  gated, permission_state, policy}` plus `hands_enabled` on the device.
- `call{capabilities}` answers at any time with the same list and the
  29-screen map (id, Arabic name, `wanees://screen/<id>` deep link, Arabic
  purpose, main actions from the button audit).
- `call{device_tool}` `{tool_id, args, turn_id}` executes and replies
  `{ok, data}` or `{ok:false, error_ar}` with `needs_approval` /
  `permission_denied` flags where they apply. Unknown tool ids answer with a
  plain Arabic error, never silence.
- Gated tools: the brain first sends `call{approve}` with a plain Arabic
  preview; the phone shows the RiskGate card and records a single-use
  approval bound to tool + canonical args + turn (SHA-256, 5-minute TTL).
  Permission is checked before the approval is consumed, so a denied
  permission never burns an approval.
- `call{browser}` reads and acts in the phone browser (mutating operations
  approval-gated; hand-over pauses for the person). `call{act}` drives the
  screen through the accessibility service; `call{stop}` cancels browser and
  screen work. Only actions with real handlers are advertised.

## The 38 capabilities

Contacts (3): list, search, create*. Calendar (2): list, create*.
Alarms (2): set*, next. Location (1): get. Notifications (2): list, post.
SMS (2): list, send*. Calls (2): log, dial*. Media (1): list.
Apps (2): list, launch*. Device (5): info, clipboard get, clipboard set,
usage stats, flashlight, vibrate, screen wake (7 with clipboard pair counted
in device group). Screen (3): capture*, open, act*. Camera (1): capture*.
Voice (1): tts speak. Open (1): url*. Chat (3): new, voice, camera.
Files (3): list, read, write*. Browser (2): read, act*.
(* = gated, 12 total: contacts.create, calendar.create, alarms.set,
sms.send, calls.dial, apps.launch, open.url, camera.capture, screen.capture,
files.write, browser.act, screen.act.)

Wired in this build (handlers did not exist before): SMS list/send, call
log/dial, alarm set/next, calendar list/create, contacts list/search/create,
location get, app list/launch, notification post, media list, clipboard,
flashlight, vibration, screen wake, usage stats, TTS, camera capture,
browser read/act, screen act, chat openers, confined file access.
Pre-existing and reused: notification listener list, accessibility service,
browser tab pool, RiskGate approval cards, hub transport.
Honest omission: no `alarms.cancel` (Android exposes no selective cancel for
another app's alarm through the APIs used here).

## One source of truth

`assets/capabilities.json` (38 capabilities + 29 screens) is the registry the
code reads for hello, `call{capabilities}`, and dispatch metadata. Unit tests
cross-check the asset against the handler map and the screen registry, so an
entry without a handler fails the build's tests.

## Tests

`WaneesCapabilitiesTest` (9 tests): known tool reaches its handler; unknown
tool answers in Arabic; gated tool without approval is refused and does not
run; an approval runs exactly once; an approval for other args is refused; a
denied permission preserves the approval; a missing parameter is named; a
throwing handler answers with its reason; asset-to-handler and
asset-to-screen parity. All 9 pass, inside the 66-test edited-area run
recorded in the Slice 1.6 proof (Gradle's test executor cannot connect over
this sandbox's loopback, so tests ran directly on the JVM; the one
loopback-bound healthz test is labeled there).

## Unverified here

- On-device execution of each capability (Slice 5).
- Brain-side consumption of synced MCP settings and memory files: the phone
  pushes them over hub `file.put`; the kernel coordinator owns the reading
  half.
- Real-microphone voice proof (standing item from Slice 3).
