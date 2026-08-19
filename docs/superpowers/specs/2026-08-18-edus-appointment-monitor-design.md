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

1. Acquire the single-flight lease, exit outside the scheduled window, and run `auth-status` before browser navigation.
2. If `auth_paused` is set, perform no browser, availability, slot, or email work; release the lease and exit silently.
3. If authentication is needed, run no more than `attempts_remaining` automatic login attempts, using a fresh CAPTCHA for every attempt.
4. After each confirmed EDUS rejection, run `auth-failed`; the third rejection opens `auth_paused`, sends one reauthentication email when requested by its `notify` response, and stops the entire workflow.
5. On successful login, run `success` and continue without an approval checkpoint. A successful login never clears a paused circuit; only `resume-auth` does.
6. Count generic network and browser failures through `error`, not `auth-failed`.
7. Open the account holder's appointment request form and select service value `27` (`ODONTOLOGIA`) and specialty value `27055` (`ODONTOLOGIA GENERAL`).
8. Read the available-slot table without selecting or reserving a slot.
9. Exit silently when no appointments are available.
10. Compare discovered slots with locally recorded notification state, email only previously unseen slots including date, time, clinic, and professional when shown, and record the notified slot identifiers locally to suppress duplicate mail.

## Reservation Flow

Availability email is informational and does not authorize booking. The task waits for the user to choose a slot. When the user responds, Codex reloads availability and verifies that the requested slot still exists. Immediately before the final reservation action, Codex presents the current date, time, clinic, and professional and requests confirmation. It proceeds only after that confirmation and reports the resulting EDUS status.

## State and Privacy

Credentials remain in the repository-root `.env` as `EDUS_CEDULA` and `EDUS_CLAVE`. `.env` is excluded through `.gitignore`. Credentials, identifiers, existing appointments, family details, and unrelated medical information must never appear in logs, state files, commits, or notifications.

Store monitor state in a local ignored file containing only notification fingerprints, timestamps, and consecutive error counts. It also stores the three-attempt authentication circuit and the one-time pause notification state. `resume-auth`, after the active lease is released, is the only operation that clears `auth_paused`. No browser cookies or session material are persisted by the monitor itself.

## Notifications and Errors

Use the connected Gmail integration to send mail only to `gilbertmg@gmail.com` for:

- newly discovered appointment slots;
- an automated reauthentication failure;
- three consecutive monitoring failures.

Transient site or network failures are logged locally and retried on the next scheduled run without consuming authentication attempts. Error messages must be sanitized. A successful check resets the consecutive-error counter. The user's authorization is only for `resume-auth` and final reservation confirmation; login and CAPTCHA recognition remain automatic.

## Validation

Implement unit tests for schedule-window evaluation, slot parsing, notification deduplication, reauthentication suppression, sanitized errors, and email composition. Browser and Gmail adapters must be replaceable with fakes so tests produce no external actions. Validate the real workflow first in read-only mode: run automated authentication, query Odontology, confirm no reservation occurs, and send a clearly labeled test email. Only after verification should the heartbeat schedules be enabled.

## Repository and Delivery

Keep changes in the current checkout without a worktree. The existing remote is not the requested destination; after implementation and verification, change `origin` to `https://github.com/gilbertmg/automatizacion-citas-edus-ccss` and push only with explicit user authorization. Never include `.env`, local state, screenshots, logs, or patient data.
