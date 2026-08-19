# EDUS Odontology Monitor Runbook

## Guardrails

- Read `.env` locally without printing values.
- Use only the official EDUS URL, `https://edus.ccss.sa.cr/eduscitasweb/`, and the connected Gmail integration.
- Never email credentials or unrelated patient data, and never emit a screenshot after credentials or patient data are visible.
- Send every Gmail message only to `gilbertmg@gmail.com`.
- Never select or confirm a slot until the user chooses it and confirms at action time.

## Scheduled Check

1. Set `$env:PYTHONPATH='src'` and run `python -m edus_monitor.cli acquire` before any other monitor action. If its JSON `acquired` value is `false`, another heartbeat owns this state path; stop silently. If it is `true`, retain the returned opaque `token` for cleanup without copying it to logs, email, or monitor state. Treat all remaining work as a `try` block and exit silently unless local time is inside an approved window: 05:00–07:59 or 22:00–23:59 in `America/Costa_Rica`.
2. Before browser navigation, run `python -m edus_monitor.cli auth-status`.
3. If its JSON `paused` value is `true`, perform no browser, availability, slot, or email work; release the lease in `finally` and exit silently.
4. Immediately before browser navigation or any other potentially long or externally visible action, run `python -m edus_monitor.cli renew <token>`. Continue only when its JSON `renewed` value is `true`; otherwise stop before the action and proceed to `finally`. Reuse the existing Chrome EDUS tab without inspecting browser storage. If login is needed, make no more than the JSON `attempts_remaining` fully automatic attempts and fetch a fresh CAPTCHA for each attempt.
5. After each explicit EDUS login rejection, renew the lease and run `python -m edus_monitor.cli auth-failed`.
6. If the `auth-failed` response has `paused: true`, stop the entire workflow. Send `reauth_email()` only when `notify: true`, after renewing the lease immediately before sending, and only to `gilbertmg@gmail.com`; then release the lease in `finally`.
7. On successful login, run `python -m edus_monitor.cli success` and continue availability monitoring without an approval checkpoint. Success never clears a paused circuit; only `resume-auth` does so.
8. Count network and browser failures through `python -m edus_monitor.cli error`, not `auth-failed`.
9. Renew before navigating to the account holder appointment form. If still owned, open it and select service `27` and specialty `27055`.
10. Read the visible slot fields, then renew before any state transition. If renewal fails, stop. If the table contains zero slots, run `python -m edus_monitor.cli success` and stop silently without invoking `diff`.
11. For every visible slot, call `slot_fingerprint(date, time, clinic, professional)` from `edus_monitor.model` in Python memory. This helper is mandatory: do not improvise hashes. It applies Unicode NFKC normalization, collapses whitespace, case-folds text, frames the four fields unambiguously, and returns SHA-256. Do not put slot details in CLI arguments, files, or logs.
12. Pass only the resulting hashes to `python -m edus_monitor.cli diff <sha256> [<sha256> ...]`. If there are no unseen hashes, run `python -m edus_monitor.cli success` and stop silently.
13. Render an availability email with `availability_email()` for unseen slots. Immediately before sending, renew the lease; if renewal fails, stop without sending. Send only to `gilbertmg@gmail.com`. After Gmail reports success, renew again before running `python -m edus_monitor.cli mark <hashes>` and `python -m edus_monitor.cli success`; stop without mutating state if renewal fails.
14. On a sanitized failure, renew before running `python -m edus_monitor.cli error`; stop without mutating state if renewal fails. Render `error_email("details withheld")` and, immediately before sending, renew again. Email it only to `gilbertmg@gmail.com` when both `renewed` and the JSON `notify` value are `true`.
15. In the `finally` path for every success, failure, and early stop after acquisition, run `python -m edus_monitor.cli release <token>`. Only the matching token releases the lock. Never expose the token in status text.

The CLI uses `$env:EDUS_MONITOR_STATE` when set, otherwise it stores hash-only state in `.edus-monitor-state.json`. The renewable single-flight lease and its advisory mutex are adjacent to that state path, so separate state paths have separate owners. Lease files contain only an opaque token and expiry timestamp. Set the variable to a local, ignored path before the first scheduled check when a different state location is needed.

Every monitor email subject begins with `[CITA EDUS] `. For the one configuration test, use `[CITA EDUS] PRUEBA — Monitor EDUS Odontología` and state that no appointment was reserved.

## Validation Runs

Before activating schedules, Task 5 performs these tentative runs without reserving an appointment:

1. Start from an expired session and verify automated reauthentication. Simulate repeated login failure, send one reauthentication notice only to `gilbertmg@gmail.com`, and verify a repeated check suppresses it.
2. Log in and navigate to Odontología General; when no slots exist, record success and send no email.
3. Use one synthetic slot; send only to `gilbertmg@gmail.com` a clearly labeled `[CITA EDUS] PRUEBA` email that says no appointment was reserved.
4. Repeat that synthetic slot and verify no duplicate email is sent to `gilbertmg@gmail.com`.
5. If a real slot appears, send its availability notification only to `gilbertmg@gmail.com` but never reserve it.

## Automated Reauthentication

Login, CAPTCHA recognition, CAPTCHA submission, and the next permitted retry are automatic. A confirmed EDUS rejection consumes one attempt; a network or browser failure does not. Never capture or emit the page after credentials or patient data are populated. Confirm success only from the EDUS route or a sanitized status message.

## Resume a Paused Login

After correcting the account-access issue, the user authorizes restarting the scheduled job by running:

```powershell
$env:PYTHONPATH='src'; python -m edus_monitor.cli resume-auth
```

If it returns `resumed: false`, wait for the active run to release its lease and retry. The next login and CAPTCHA recognition are automatic. User authorization applies only to restarting the scheduled job, not to each login step.

## User-Approved Reservation

Reopen the table, verify the chosen slot still exists, show its current details, and request confirmation immediately before clicking the final reservation control.
