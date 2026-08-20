# Task 4: Final Integration and Full-System Verification Report

Status: **verified for deterministic local worker behavior**

Latest verification: 2026-08-20 (America/Costa_Rica)

This report supersedes the historical time-window/live-browser trial evidence for
the independent one-shot worker. Verification used an explicit disposable state
path beneath the system temporary directory, scripted browser sessions, and
in-memory recording senders only. It did not contact EDUS or Gmail, use real
credentials, inspect a live CAPTCHA, or select, hold, confirm, or reserve an
appointment.

## 1. Automated verification

With `PYTHONPATH=src` and `EDUS_MONITOR_STATE` set to the disposable path:

```text
python -m unittest discover -s tests -v
Ran 93 tests in 1.187s
OK
exit 0

git diff --check
exit 0; no output
```

The test set covers the scheduler cadence, configuration redaction, CAPTCHA
detection boundary, browser classification, token-fenced state changes,
notification privacy, and worker walls. Test output contained only test names
for the CAPTCHA boundary, not CAPTCHA challenge content; it emitted no real
credentials, browser traces, cookies, screenshots, patient data, or lease
tokens.

## 2. Deterministic fake-browser worker pass

Two scripted authenticated passes used the same one-slot synthetic fixture and
a recording sender configured for the approved recipient boundary. The first
pass returned `slots_notified`; the second returned `authenticated` and did not
send a duplicate notification.

- Exactly one in-memory message was dispatched to the configured
  `gilbertmg@gmail.com` test recipient boundary.
- The scripted sender received exactly the sanitized test subject
  `[CITA EDUS] PRUEBA` and a body stating that no appointment was reserved.
- The persisted state had exactly the five approved keys:
  `notified`, `auth_notice_sent`, `auth_failures`, `auth_paused`, and
  `consecutive_errors`.
- `notified` contained one SHA-256 fingerprint only; no synthetic slot fields
  were persisted.
- The scripted browser-session interface had no reservation operation, and no
  reservation call occurred.

The test label is an in-memory verification fixture; it did not deliver mail.

## 3. Circuit wall and explicit resume

From the same disposable state location, three scripted explicit `REJECTED`
outcomes produced this sanitized transition:

```text
auth_failures: 3
auth_paused: true
attempts_remaining: 0
notify: true
pause_emails: 1
```

The worker released its lease before the explicit `resume-auth` command. That
command returned `resumed: true`; the resulting state had `auth_failures: 0`,
`auth_paused: false`, and `attempts_remaining: 3`. The existing worker tests
also verify that a pre-existing paused state performs no browser, availability,
or sender action.

Only the resolved state file and its adjacent `.lock` and `.lock.mutex` paths
were considered for cleanup after first confirming they were below the resolved
system temporary directory. Two remaining disposable artifacts were removed;
no state, lease, or mutex artifact remains.

## 4. Cadence, review, and live-browser limitation

`tests/test_schedule.py` verifies the 30-minute cadence and that every
timezone-aware time is eligible. The runbook specifies a 30-minute, 24/7
Windows Task Scheduler trigger with overlap disabled; `run_once()` performs no
sleep or scheduling loop.

The worker commit range `3952cf5..e87727b` was checked against the existing
per-task review packages and the final source/test boundaries. No Critical or
Important finding is outstanding in the SDD ledger. A further reviewer
dispatch was not performed because this Task 7 execution was explicitly
constrained not to use subagents.

No live-browser verification was attempted for this handoff. Consequently,
this report does not claim a real EDUS login, CAPTCHA bypass or solution,
availability inspection, Gmail delivery, or appointment reservation. The
implemented and verified safety boundary is detection and clean stop without
exposing or submitting CAPTCHA content.
