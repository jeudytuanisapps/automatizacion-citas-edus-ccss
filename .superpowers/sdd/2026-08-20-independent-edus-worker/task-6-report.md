# Task 6 Report: Standalone Entry Point and Scheduler Documentation

## Delivered

- Added `python -m edus_monitor.worker --once [--state PATH] [--headless|--headed]`.
- The entry point loads `WorkerSettings`, applies state/display overrides, builds a lazy Playwright factory, invokes `run_once` exactly once, and emits only `{"status": "..."}`.
- Added a module execution guard so the documented `python -m` command is active.
- Preserved the host-owned `EmailSender` boundary. Production `Email` values carry the fixed `gilbertmg@gmail.com` recipient; no SMTP, Gmail, configurable-recipient, or mail credential implementation was added. A missing host resolver on an active pass returns the sanitized `configuration_error` status before browser work.
- Replaced windowed/watchdog and appointment-action guidance with the read-only 30-minute, 24/7, overlap-disabled Windows Task Scheduler procedure.
- Documented the CAPTCHA rule verbatim: "detect and stop this pass without exposing the challenge." The documents prohibit capture, solving, filling, and submission.

## Test-driven development evidence

1. Added CLI and documentation regression tests before the entry point existed.
2. Ran `$env:PYTHONPATH='src'; python -m unittest tests.test_worker -v` and observed the expected red failures: missing `_host_email_sender` test seam and missing 30-minute documentation.
3. Added the entry-point implementation, then added a subprocess regression for `python -m edus_monitor.worker --once`.
4. The subprocess regression failed as expected with exit code `0` before the module guard; after adding the guard it passed with exit code `2` and only `{"status": "configuration_error"}`.

## Verification

- Full suite: `$env:PYTHONPATH='src'; python -m unittest discover -s tests -v` — 91 tests passed.
- Documentation safety scan: no retired window, old cadence, or CAPTCHA-submission instruction remains; only the required `30 minutes`, `24/7`, and `--once` guidance is present.
- `git diff --check` completed without whitespace errors.

## Self-review

- `--once` is required; there is no loop or sleep.
- `--headless` and `--headed` are mutually exclusive.
- Configuration and unexpected worker failures use sanitized statuses and nonzero exits; safe scheduler outcomes, including the pause and CAPTCHA stop, return zero.
- No status serializes credentials, appointment fields, CAPTCHA content, or lease tokens.
- Documentation preserves `auth_paused` as an absolute wall with `resume-auth` as its sole explicit reset, requires no Scheduler overlap, and forbids appointment actions.

## Concern / operational handoff

The repository intentionally cannot deliver email by itself. Before enabling the scheduler, the host must install its approved `EmailSender` resolver/integration. Until then the standalone command intentionally fails closed with `configuration_error`; this avoids fictitious delivery and avoids introducing mail secrets.

## Review Fix Round 1

- Added the concrete, host-owned `EDUS_EMAIL_SENDER=package.module:factory` resolver path. It accepts only a public dotted Python module name and public factory identifier, imports the host-deployed module lazily, invokes a zero-argument factory, and requires a callable `send(Email)` method on its result.
- Resolver input is validated before import. Missing, malformed, unavailable, non-callable, or invalid adapters become only the sanitized `configuration_error` status and prevent browser work.
- Added a regression that injects a fake module factory and verifies that `main` resolves the sender and invokes `run_once` once. The existing missing-resolver regression continues to prove fail-closed behavior.
- Changed all returned `WorkerStatus` values, including `transient_error`, to exit zero. Configuration failures and unexpected exceptions remain nonzero. Added a regression that covers every worker status.
- Updated the runbook, guide, README, and repository instructions with the resolver contract and recoverable-exit behavior.

## Final review fix wave

- `main()` now passes the host resolver into `run_once()` without invoking it. `run_once()` acquires the lease and checks the acknowledged pause wall first; `busy` and already-notified `paused` runs therefore execute no arbitrary host factory code.
- Active runs and pending pause-notice retries still resolve the approved factory before browser work and fail closed with only `configuration_error` when the resolver is missing or invalid.
- Focused regressions exercise real lease/state paths and prove the resolver remains untouched for both busy and acknowledged-paused runs.
