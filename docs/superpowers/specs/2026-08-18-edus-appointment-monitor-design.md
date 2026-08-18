# EDUS Odontology Appointment Monitor Design

## Purpose

Build a recurring, semi-automated monitor for appointment availability in EDUS. It checks appointments for the account holder under `ODONTOLOGIA` and `ODONTOLOGIA GENERAL`, emails new availability to `gilbertmg@gmail.com`, and pauses for explicit user approval before any reservation. It never books unattended.

## Scheduling

Use Codex heartbeat automations attached to the current task so each run retains the task context. Run every five minutes in two Costa Rica time windows:

- 05:00 through 07:59
- 22:00 through 23:59

The timezone is `America/Costa_Rica`. Runs outside these windows are unnecessary. The computer must be awake and Codex available for local automation runs.

## Monitoring Flow

Each run follows this sequence:

1. Check whether the existing EDUS browser session is authenticated.
2. If authentication is required, send one reauthentication email and pause until the user completes login and any CAPTCHA.
3. Open the account holder's appointment request form.
4. Select service value `27` (`ODONTOLOGIA`) and specialty value `27055` (`ODONTOLOGIA GENERAL`).
5. Read the available-slot table without selecting or reserving a slot.
6. Exit silently when no appointments are available.
7. Compare discovered slots with locally recorded notification state.
8. Email only previously unseen slots, including date, time, clinic, and professional when shown.
9. Record the notified slot identifiers locally to suppress duplicate mail.

## Reservation Flow

Availability email is informational and does not authorize booking. The task waits for the user to choose a slot. When the user responds, Codex reloads availability and verifies that the requested slot still exists. Immediately before the final reservation action, Codex presents the current date, time, clinic, and professional and requests confirmation. It proceeds only after that confirmation and reports the resulting EDUS status.

## State and Privacy

Credentials remain in the repository-root `.env` as `EDUS_CEDULA` and `EDUS_CLAVE`. `.env` is excluded through `.gitignore`. Credentials, identifiers, existing appointments, family details, and unrelated medical information must never appear in logs, state files, commits, or notifications.

Store monitor state in a local ignored file containing only notification fingerprints, timestamps, and consecutive error counts. A reauthentication flag prevents repeated login emails until a successful session resets it. No browser cookies or session material are persisted by the monitor itself.

## Notifications and Errors

Use the connected Gmail integration to send mail only to `gilbertmg@gmail.com` for:

- newly discovered appointment slots;
- the first detection of an expired session;
- three consecutive monitoring failures.

Transient site or network failures are logged locally and retried on the next scheduled run. Error messages must be sanitized. A successful check resets the consecutive-error counter.

## Validation

Implement unit tests for schedule-window evaluation, slot parsing, notification deduplication, reauthentication suppression, sanitized errors, and email composition. Browser and Gmail adapters must be replaceable with fakes so tests produce no external actions. Validate the real workflow first in read-only mode: authenticate manually, query Odontology, confirm no reservation occurs, and send a clearly labeled test email. Only after verification should the heartbeat schedules be enabled.

## Repository and Delivery

Keep changes in the current checkout without a worktree. The existing remote is not the requested destination; after implementation and verification, change `origin` to `https://github.com/gilbertmg/automatizacion-citas-edus-ccss` and push only with explicit user authorization. Never include `.env`, local state, screenshots, logs, or patient data.
