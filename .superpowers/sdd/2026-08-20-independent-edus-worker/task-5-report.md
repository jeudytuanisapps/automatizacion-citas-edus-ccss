# Task 5 Report: Independent EDUS Monitoring Worker

## Delivered

- Added `edus_monitor.worker` with an injected `EmailSender` port, explicit
  `WorkerStatus` values, `WorkerResult`, and one-pass `run_once()`.
- Acquires one 30-minute `StateLock` lease before any browser interaction and
  releases it in `finally`. A busy lease exits before constructing a browser.
- Treats persisted `auth_paused` as an absolute wall. The only notification
  while the circuit is paused is the freshly triggered third-rejection notice,
  sent only after a fresh lease renewal.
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

- Authentication success now calls `record_success()` through a freshly
  renewed, token-fenced state update before `read_slots()`. Consequently, a
  later availability-read failure cannot preserve partial authentication
  rejections and turn the next explicit rejection into a false circuit pause.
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
