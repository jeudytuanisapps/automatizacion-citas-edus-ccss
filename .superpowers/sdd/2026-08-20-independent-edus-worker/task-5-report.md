# Task 5 Report: Independent EDUS Monitoring Worker

## Delivered

- Added `edus_monitor.worker` with an injected `EmailSender` port, explicit
  `WorkerStatus` values, `WorkerResult`, and one-pass `run_once()`.
- Acquires one 30-minute `StateLock` lease before any browser interaction and
  releases it in `finally`. A busy lease exits before constructing a browser.
- Treats persisted `auth_paused` with an acknowledged notice as an absolute
  wall. A newly opened circuit leaves its pause notice pending; a later paused
  pass may retry only that notice, and successful delivery is acknowledged by
  a token-fenced state update.
- Counts only an explicit `LoginOutcome.REJECTED` against the three-attempt
  circuit. CAPTCHA and transient/unknown browser outcomes do not consume an
  authentication attempt. Transient paths use the generic error circuit.
- Uses token-fenced `StateLock.update_state()` for every state change and
  renews before each email. A lost lease stops before later state or email
  mutation.
- Reads only configured Odontología General service/specialty slots; it has no
  reservation code or reservation call. Slot fingerprints are recomputed in
  memory and only SHA-256 values are persisted for deduplication.

## Tests

- Added worker boundary tests for busy, paused, authentication retry/pause,
  CAPTCHA, transient and unknown login outcomes, lease loss, read-only slot
  reads, privacy, and hash-only deduplication.
- Focused command: `$env:PYTHONPATH='src'; python -m unittest tests.test_worker tests.test_notifications -v`
  - Result: 15 tests passed.
- Full command: `$env:PYTHONPATH='src'; python -m unittest discover -s tests -v`
  - Result: 81 tests passed.
- `git diff --check` completed with no whitespace findings after staging.

## Review Notes

The review checked that all sensitive values remain out of worker output and
generic error email content, no CAPTCHA challenge is handled by the worker,
and no execution path invokes a reservation operation. Availability emails
deliberately contain only appointment availability fields rendered by the
existing privacy-reviewed notification function; persisted state contains
only fingerprints and monitor counters.

## Review Fixes (Round 1)

- Authentication success now calls the dedicated `record_auth_success()`
  transition through a freshly renewed, token-fenced state update before
  `read_slots()`. It clears partial authentication rejections without clearing
  `consecutive_errors`; only a completed no-slot or notified pass calls
  `record_success()` and resets the generic-error circuit.
- Added a fresh `renew()` before transient-error updates, rejected-login
  updates, authenticated-success updates, and zero-slot-success updates. Each
  renewal failure returns `LEASE_LOST` without performing the following state
  mutation. Email sends retain their preceding renewal checks.
- Generic error-email delivery failures now return `notification_sent=False`.
- A pass deduplicates equal recomputed fingerprints before rendering the
  availability email, so duplicated adapter rows generate one notification
  entry and one persisted fingerprint.

## Review-Fix Tests

- Added regressions for successful login followed by read failure and a later
  rejection, lease loss immediately before transient/rejection/zero-slot
  mutations, failed generic-error email delivery, and duplicate slots in one
  scan.
- Focused command: `$env:PYTHONPATH='src'; python -m unittest tests.test_worker tests.test_notifications -v`
  - Result: 21 tests passed.
- Full command: `$env:PYTHONPATH='src'; python -m unittest discover -s tests -v`
  - Result: 87 tests passed.

## Final review fix wave

- Three authenticated read failures and three availability-sender failures now reach the third generic-error threshold instead of being reset at login.
- The third rejection persists `auth_notice_sent: false`; sender failure or lease loss leaves it pending. A successful delivery is acknowledged only while the lease token remains current. A sent pause is then an absolute browser/availability/sender wall.
- Every availability, pause, and generic-error notification carries the fixed `gilbertmg@gmail.com` recipient embedded by the production renderer.
- Final focused command: `python -m unittest tests.test_worker tests.test_notifications -v` — 35 tests passed.
