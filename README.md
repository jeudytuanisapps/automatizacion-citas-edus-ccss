# EDUS availability monitor

This repository contains a privacy-safe, read-only monitor for Odontología General availability in the official EDUS site. It reads availability and can notify through a host-provided email boundary; it never selects, confirms, or books an appointment.

## Local setup

Use Python 3.11+ and keep `EDUS_CEDULA` and `EDUS_CLAVE` only in the ignored local `.env` or a secure environment store.

```powershell
python -m pip install -e ".[worker]"
playwright install chromium
$env:PYTHONPATH='src'; python -m unittest discover -s tests -v
```

## One-shot worker

The worker deliberately has no internal loop. Run one pass with:

```powershell
$env:PYTHONPATH='src'
python -m edus_monitor.worker --once --headless --state C:\secure-local\edus-monitor-state.json
```

It produces only sanitized JSON status. Every rendered `Email` has the fixed recipient `gilbertmg@gmail.com`; the repository supplies the `EmailSender` interface, not an SMTP, Gmail, or configurable-recipient setup. The host supplies `EDUS_EMAIL_SENDER=package.module:factory`, a zero-argument factory returning an object with `send(Email)`. The factory is resolved only after lease acquisition and the already-notified pause wall, so busy and fully paused passes do not execute host factory code. Without a valid, loadable host factory, an active pass exits with `configuration_error` before browser work. Recoverable transient statuses exit zero; only configuration and unexpected unrecoverable errors are nonzero.

CAPTCHA safety boundary: **detect and stop this pass without exposing the challenge.** The worker does not capture, solve, fill, or submit a CAPTCHA. After three confirmed login rejections, `auth_paused` stops all browser and availability work. Only an undelivered pause notice may be retried; after its lease-fenced acknowledgement the state is an absolute sender wall. An authorized user must run `$env:PYTHONPATH='src'; python -m edus_monitor.cli resume-auth` to reset the circuit.

## Scheduler

Configure one Windows Task Scheduler task every **30 minutes**, **24/7**, with **Do not start a new instance** enabled. Its action invokes the one-shot command above and receives credentials plus the host email integration from the task account or secure secret store, never from echoed command arguments.

See [EDUS-Monitor-Runbook.md](EDUS-Monitor-Runbook.md) for the operational procedure and [EDUS-Citas-Automation-Guide.md](EDUS-Citas-Automation-Guide.md) for the safety model.
