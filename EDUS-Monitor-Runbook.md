# EDUS Odontology Monitor Runbook

## Guardrails

- Use only the official EDUS URL: `https://edus.ccss.sa.cr/eduscitasweb/`.
- The worker is read-only. It may read Odontología General availability and notify through the host-provided `EmailSender`; it must never select, confirm, or book an appointment.
- Keep `EDUS_CEDULA` and `EDUS_CLAVE` in the ignored local `.env` or the scheduler account's secret store. Never place them in task arguments, logs, status output, email, or state.
- CAPTCHA safety boundary: **detect and stop this pass without exposing the challenge.** Do not capture, solve, fill, or submit a challenge.
- `auth_paused` is an absolute wall. After three confirmed login rejections, only `python -m edus_monitor.cli resume-auth` may restart login attempts.

## Host email integration

Every rendered `Email` carries the fixed recipient `gilbertmg@gmail.com`; there is no configurable-recipient setting. This repository intentionally contains no SMTP, Gmail, or mail credential configuration. The host integration must send the already-rendered privacy-safe `Email` object to that embedded recipient and must not expose its delivery credentials to the worker.

Set `EDUS_EMAIL_SENDER` to the host-deployed, zero-argument factory path `package.module:factory`. The parser accepts only public Python identifiers in the dotted module path and factory name. The factory must return an object with a callable `send(Email)` method. It is the approved host adapter that may use the connected Gmail integration; do not replace it with a no-op sender or add mail credentials to the repository.

The worker acquires the lease and checks the sent-notice pause wall before it resolves this host factory, so `busy` and already-notified `paused` passes do not execute host factory code. An active pass, including a pending pause-notice retry, fails closed with `{"status": "configuration_error"}` when this setting is absent, malformed, unavailable, or invalid.

## Windows Task Scheduler

Create one task under the account that owns the local secrets and host email integration.

1. On **Triggers**, use a repeating trigger every **30 minutes**, **24/7** (duration: indefinitely).
2. On **Settings**, choose **Do not start a new instance** when the task is already running. The worker's renewable lease and opaque token are a second single-flight wall for a shared state path.
3. On **Actions**, use the Python interpreter as the program and this argument string:

   ```text
   -m edus_monitor.worker --once --headless --state C:\secure-local\edus-monitor-state.json
   ```

   Set **Start in** to the repository root. Provision `PYTHONPATH=src`, `EDUS_CEDULA`, `EDUS_CLAVE`, and `EDUS_EMAIL_SENDER=package.module:factory` through the task account or its approved secret mechanism. Do not echo secrets in the action, command line, output, or logs.
4. The command emits one sanitized JSON status line and exits. It never sleeps or starts a scheduling loop.

The state path is local and ignored. It stores hash-only notification state; its adjacent lease files store only an opaque token and expiry. Do not log or copy the token.

## One-pass behavior

Each invocation runs `python -m edus_monitor.worker --once` exactly once. The worker uses a fresh Playwright session, reads only service `27` and specialty `27055`, deduplicates by fingerprint, and sends a notification only through the host boundary for unseen availability.

`busy`, `paused`, `auth_paused`, `no_slots`, `captcha_blocked`, `transient_error`, and completed read-only passes are normal scheduler outcomes. Recoverable transient failures return zero. Only configuration failures and unexpected unrecoverable worker errors are nonzero; JSON status contains no credentials, challenge data, patient data, slot data, or lease token.

## Authentication and CAPTCHA

A confirmed rejection consumes one authentication attempt. Network and browser failures do not. After the third confirmed rejection, the worker records `auth_paused`, stops all browser and availability activity, and leaves the sanitized reauthentication notification pending until delivery is acknowledged under the current lease. A later paused pass may retry only that pending notice; once acknowledged, the pause is an absolute wall for browser, availability, and sender work. If lease ownership is lost after external delivery but before acknowledgement, the pending notice may be retried.

When CAPTCHA is detected, **detect and stop this pass without exposing the challenge.** It consumes no authentication attempt and makes no browser action that advances the login flow.

## Resume a paused login

After the account-access issue has been corrected, an authorized user may run:

```powershell
$env:PYTHONPATH='src'; python -m edus_monitor.cli resume-auth
```

If the response is `{"resumed": false}`, wait for the active pass to release its lease, then retry. This is the only explicit reset for the pause.

## Pre-activation checks

Before enabling the task, use disposable state and test doubles to verify that a busy lease exits without browser work, a paused state exits without browser work, a CAPTCHA produces `captcha_blocked`, and repeated synthetic availability is notified only once. Do not use an actual appointment as a test fixture.
