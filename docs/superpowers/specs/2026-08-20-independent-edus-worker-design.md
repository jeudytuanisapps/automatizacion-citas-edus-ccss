# Independent EDUS Worker Design

## Status

Proposed design for review. Implementation must not start until this
specification is accepted.

## Purpose

Add an independent, one-shot browser worker for the EDUS Odontología monitor.
The worker is invoked every 30 minutes, 24 hours a day, and performs one
read-only monitoring pass. It reuses the existing authentication circuit
breaker, privacy-safe notifications, and single-flight lease without adding
an approval checkpoint to ordinary login.

## Goals

- Run one isolated monitoring pass every 30 minutes, 24/7.
- Use Playwright through a small browser adapter rather than coupling browser
  details to the state machine or scheduler.
- Load `EDUS_CEDULA` and `EDUS_CLAVE` only from the local `.env`/environment and
  never print, persist, or email them.
- Keep login automatic when EDUS accepts the submitted credentials.
- Detect and record a CAPTCHA challenge without bypassing an anti-bot control
  or automatically submitting a guessed solution. A challenge ends that pass
  cleanly; it does not consume a confirmed-login-rejection attempt.
- Stop the complete workflow when `auth_paused` is true.
- Count only explicit EDUS login rejections, up to three per circuit, and send
  one sanitized pause notice on the third rejection.
- Query Odontología General in read-only mode and never select, hold, or reserve
  an appointment.
- Keep tests deterministic with a fake browser and an explicit disposable
  state path.

## Non-goals

- CAPTCHA bypass, CAPTCHA-solving automation, stealth techniques, or evasion of
  EDUS anti-bot controls.
- A resident daemon, web dashboard, or remote credential service.
- Automatic appointment selection or reservation.
- Changing the final user-confirmed reservation step.

## Options considered

### One-shot worker plus Windows Task Scheduler (selected)

`python -m edus_monitor.worker --once` performs exactly one pass and exits.
Windows Task Scheduler invokes it on a 30-minute trigger with overlap disabled.
This keeps failure recovery and observability simple, and a stale browser
cannot keep an in-process loop alive indefinitely.

### Resident Python loop

A process sleeps for 30 minutes between passes. It is easy to start manually,
but it is harder to recover from a hung browser or a process restart and makes
lease ownership less obvious.

### Windows service

A service gives stronger lifecycle guarantees but adds installation,
permissions, and operational surface that are not required for this monitor.

## Architecture

### Worker orchestration

`edus_monitor.worker` owns the one-pass lifecycle:

1. Resolve an explicit state path and acquire the existing renewable lease.
2. Exit without side effects if another run owns the lease.
3. Check `auth-status`; if paused, perform no browser, availability, or email
   work and release the lease.
4. Renew immediately before browser navigation and before every state or email
   mutation. A failed renewal ends the pass before that action.
5. Ask the browser adapter to authenticate and classify the result as
   `authenticated`, `rejected`, `captcha_blocked`, or `transient_error`.
6. Record only confirmed rejections through the three-attempt circuit. A third
   rejection stops the pass and sends the existing sanitized pause notice.
7. On authentication success, query only the configured Odontología General
   service and specialty, fingerprint visible slots in memory, and use the
   existing hash-only notification flow.
8. Always close the browser and release the matching lease token in `finally`.

Lease-sensitive transitions use the active token (or a token-checked store
operation) so an old worker cannot mutate state after ownership changes.

### Browser adapter

`edus_monitor.browser` exposes a narrow interface for navigation, credential
submission, CAPTCHA observation, login-result classification, and read-only
slot extraction. The worker depends on this interface, not on Playwright page
objects. The production adapter uses the official EDUS URL only. The test
adapter returns scripted results and synthetic, non-identifying slots.

The adapter must not capture or emit screenshots, HTML, CAPTCHA text, or page
content after credentials or patient data are present. It must not expose
browser storage or cookies to logs.

### CAPTCHA observation

`edus_monitor.captcha` contains a detector/observer that identifies the
presence and type of a CAPTCHA challenge from the visible login state. It may
use image metadata or a local OCR component for diagnostics, but the result is
never submitted automatically and the challenge value is never persisted,
logged, or emailed. The worker returns `captcha_blocked`, closes the browser,
and lets the next 30-minute pass retry. This is an intentional safety boundary,
not a user-approval prompt in the normal login path.

### Scheduling and configuration

The project exposes the one-shot worker command and documents a Windows Task
Scheduler trigger with a 30-minute repetition interval, 24/7, and “do not
start a new instance” enabled. The scheduler owns cadence; the worker does
not sleep. Existing Costa Rica timezone helpers remain available for message
timestamps but no longer gate execution by the old morning/evening windows.

The worker reads:

- `EDUS_CEDULA` and `EDUS_CLAVE` from the environment;
- `EDUS_MONITOR_STATE` for the hash-only state path;
- optional browser/headless settings from non-secret configuration.

## Error and privacy handling

- Explicit EDUS rejection: consume one circuit attempt; after three, set
  `auth_paused`, send one `[CITA EDUS]` reauthentication notice, and stop all
  work.
- CAPTCHA challenge: return `captcha_blocked`, do not consume an auth attempt,
  and do not send challenge contents.
- Network, browser, timeout, or parsing failure: use the existing generic error
  path; it does not consume an auth attempt.
- Paused circuit: absolute wall; no browser, appointment, or email action other
  than the already-specified pause notice and lease cleanup.
- Every notification is addressed only to `gilbertmg@gmail.com`, contains
  sanitized status text, and states that no appointment was reserved.

## Testing strategy

Add unit tests before implementation for:

- 30-minute cadence configuration and removal of the old window gate;
- worker exit when the lease is busy or `auth_paused` is true;
- automatic successful login and read-only Odontología query;
- one, two, and three explicit rejection transitions, including one pause email;
- CAPTCHA detection returning `captcha_blocked` without state mutation;
- transient browser/network errors not consuming auth attempts;
- failed lease renewal preventing the next browser/state/email action;
- token/lease fencing against a stale worker;
- sanitized test email and zero reservation calls;
- disposal of the temporary state path and browser context.

No test may contact live EDUS, transmit real credentials, solve a real CAPTCHA,
or select/reserve an appointment.

## Acceptance criteria

The worker is acceptable when a fresh disposable-state test run demonstrates:

1. a pass is runnable every 30 minutes with no time-of-day gate;
2. login is attempted automatically until EDUS accepts, a CAPTCHA blocks, or
   three explicit rejections open the circuit;
3. `auth_paused` prevents every downstream action;
4. Odontología General is queried read-only and all notification content is
   sanitized;
5. no reservation control is ever called; and
6. the complete unit suite and `git diff --check` pass.
