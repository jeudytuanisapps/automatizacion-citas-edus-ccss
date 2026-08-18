# EDUS Odontology Monitor Runbook

## Guardrails

- Read `.env` locally without printing values.
- Use only the official EDUS URL, `https://edus.ccss.sa.cr/eduscitasweb/`, and the connected Gmail integration.
- Never email credentials or unrelated patient data.
- Send every Gmail message only to `gilbertmg@gmail.com`.
- Never select or confirm a slot until the user chooses it and confirms at action time.

## Scheduled Check

1. Exit silently unless local time is inside an approved window: 05:00–07:59 or 22:00–23:59 in `America/Costa_Rica`.
2. Set `$env:PYTHONPATH='src'` and reuse the existing Chrome EDUS tab; do not inspect browser storage.
3. If logged out, run `python -m edus_monitor.cli auth-required`; render `reauth_email()` from `edus_monitor.notifications` and email it only to `gilbertmg@gmail.com` when the JSON `notify` value is `true`, then stop.
4. Open the account holder appointment form and select service `27` and specialty `27055`.
5. Read visible slot fields and compute SHA-256 fingerprints in memory. Pass only hashes to `python -m edus_monitor.cli diff <sha256> [<sha256> ...]`; do not include slot details in CLI arguments or state.
6. If there are no unseen hashes, run `python -m edus_monitor.cli success` and stop silently.
7. Render an availability email with `availability_email()` for unseen slots and send it only to `gilbertmg@gmail.com`.
8. After Gmail reports success, run `python -m edus_monitor.cli mark <hashes>` and then `python -m edus_monitor.cli success`.
9. On a sanitized failure, run `python -m edus_monitor.cli error`; render `error_email("details withheld")` and email it only to `gilbertmg@gmail.com` when its JSON `notify` value is `true`.

The CLI uses `$env:EDUS_MONITOR_STATE` when set, otherwise it stores hash-only state in `.edus-monitor-state.json`. Set that variable to a local, ignored path before the first scheduled check when a different state location is needed.

Every monitor email subject begins with `[CITA EDUS] `. For the one configuration test, use `[CITA EDUS] PRUEBA — Monitor EDUS Odontología` and state that no appointment was reserved.

## Validation Runs

Before activating schedules, Task 5 performs these tentative runs without reserving an appointment:

1. Start from an expired session; send one reauthentication notice only to `gilbertmg@gmail.com`, then verify a repeated check suppresses it.
2. Log in and navigate to Odontología General; when no slots exist, record success and send no email.
3. Use one synthetic slot; send only to `gilbertmg@gmail.com` a clearly labeled `[CITA EDUS] PRUEBA` email that says no appointment was reserved.
4. Repeat that synthetic slot and verify no duplicate email is sent to `gilbertmg@gmail.com`.
5. If a real slot appears, send its availability notification only to `gilbertmg@gmail.com` but never reserve it.

Credentials and CAPTCHA completion always require the user's action-time approval. Do not enter credentials or proceed past a CAPTCHA without that approval.

## User-Approved Reservation

Reopen the table, verify the chosen slot still exists, show its current details, and request confirmation immediately before clicking the final reservation control.
