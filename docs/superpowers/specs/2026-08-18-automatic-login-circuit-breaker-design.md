# Automatic Login Circuit Breaker Design

## Purpose

Keep EDUS authentication fully automatic while preventing repeated login failures from locking the user's account. The monitor may attempt login at most three times. After the third failed attempt, it pauses the entire scheduled workflow, sends one privacy-safe email, and remains blocked until the user explicitly resumes the scheduled job. Resuming authorizes the job to run again; it does not authorize an individual login because login and CAPTCHA recognition never require user approval.

## State Model

Extend `MonitorState` with two persisted fields:

- `auth_failures`: the number of failed automatic login attempts since the last successful login or explicit resume, constrained to `0..3`;
- `auth_paused`: whether authentication has opened the circuit breaker and blocked the scheduled workflow.

Continue using `auth_notice_sent` to suppress duplicate pause emails. Loading an older state file defaults the new fields to zero and false. Malformed values cause the store to recover to an empty state using the existing privacy-safe recovery behavior. State files continue to contain only hashes, booleans, and counters.

The state transitions are:

- `record_auth_failure()` increments `auth_failures` up to three. The third failure sets `auth_paused`, marks the notice as sent, and requests exactly one notification.
- Further failure records while paused do not increment the counter or request another notification.
- `resume_auth()` clears `auth_failures`, `auth_paused`, and the pause-notice flag.
- `record_success()` clears partial authentication failures only while the circuit is closed and always resets consecutive generic errors. It never clears `auth_paused`; only `resume_auth()` can reopen a paused job.

## CLI Contract

Add three machine-readable commands:

- `auth-status` returns `paused` and `attempts_remaining` without changing state.
- `auth-failed` records one confirmed login rejection and returns `failures`, `attempts_remaining`, `paused`, and `notify`.
- `resume-auth` clears the authentication circuit breaker and returns `resumed`. Because this is a standalone user action, it first acquires the existing state lease; if a scheduled run still owns the lease, it returns `resumed: false` without changing state so the user can retry after that run releases it.

Keep `auth-required` temporarily for compatibility, but scheduled runs stop using it. All CLI output remains JSON and must not contain credentials, CAPTCHA text, patient data, or diagnostic details.

## Scheduled Workflow

After acquiring the renewable lease and checking the approved Costa Rica time window, the scheduled run calls `auth-status` before any browser action. When `paused` is true, nothing beyond cleanup can proceed: do not navigate, attempt login, query availability, process slots, or send appointment mail. Release the lease and exit silently.

When authentication is required and the circuit is closed, run automatic login with automatic CAPTCHA recognition. Use at most the reported `attempts_remaining`; obtain a fresh CAPTCHA for every retry. After each explicit EDUS login rejection, renew the lease and call `auth-failed` before another browser action.

On successful authentication, call `success` and continue the normal availability workflow. If `auth-failed` returns `paused: true`, stop all browser and appointment work. When `notify` is true, send one email stating that the scheduled job stopped after three automatic login failures and explaining that the user can run `python -m edus_monitor.cli resume-auth` after reviewing the issue. Release the lease in the existing `finally` path.

Network, browser, or unrelated EDUS failures continue through the existing generic error counter and do not consume an authentication attempt unless EDUS explicitly rejects the login.

## Resume Semantics

The user reviews the reported problem and explicitly invokes `resume-auth`. That command only closes the circuit breaker and resets the three-attempt budget. It never performs a login and does not introduce an approval checkpoint into authentication.

At the next eligible scheduled execution, the monitor runs login and CAPTCHA recognition automatically. If three new login attempts fail, the circuit opens again and another single pause email may be sent for that new cycle.

## Notifications and Privacy

Update the reauthentication email to make all of the following explicit:

- three automatic login attempts failed;
- the scheduled job is completely paused;
- no monitoring work can occur while paused because authentication is a wall;
- `resume-auth` re-enables the scheduled job after user review;
- the next login is automatic and does not require approval;
- credentials and CAPTCHA values must never be sent by email.

Retain the existing rules against screenshots containing credentials or patient data and against unattended appointment reservation.

## Testing

Add state tests for the first two failures, the third-failure transition, saturation while paused, successful-login reset while closed, explicit-resume reset, `success` preserving a paused circuit, backward-compatible loading, malformed new fields, and persistence containing only approved fields. Add CLI tests for `auth-status`, all `auth-failed` responses, a busy and successful `resume-auth`, and `success` preserving a paused circuit. Update notification tests to require automatic-login and paused-job wording while rejecting manual-login, CAPTCHA-completion, or per-login approval instructions.

Run the complete `unittest` suite and `git diff --check`. Browser tests remain read-only with respect to appointments and must not reserve a slot.
