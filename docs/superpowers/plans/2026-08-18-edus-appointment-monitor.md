# EDUS Odontology Appointment Monitor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a semi-automated Codex heartbeat monitor that checks EDUS Odontology availability, emails new slots to `gilbertmg@gmail.com`, and requires confirmation before booking.

**Architecture:** A small standard-library Python package owns deterministic scheduling, deduplication, error state, and email rendering. Codex heartbeat runs use the repository runbook to control the existing Chrome session and connected Gmail integration; browser and Gmail actions remain outside the Python package. Two heartbeat schedules invoke the same runbook, while a local ignored JSON file stores only hashes and counters.

**Tech Stack:** Python 3.11+, `unittest`, Codex Browser, connected Gmail integration, Codex heartbeat automations

**Spec:** `docs/superpowers/specs/2026-08-18-edus-appointment-monitor-design.md`

## Global Constraints

- Monitor only the account holder's `ODONTOLOGIA` service (`27`) and `ODONTOLOGIA GENERAL` specialty (`27055`).
- Run every five minutes during 05:00–07:59 and 22:00–23:59 in `America/Costa_Rica`.
- Send notifications only to `gilbertmg@gmail.com` for new slots, automated reauthentication failure, and the third consecutive failure.
- Never reserve unattended; recheck the chosen slot and request action-time confirmation immediately before booking.
- Never persist or report credentials, patient identifiers, existing appointments, family details, cookies, or unrelated medical data.
- Keep `.env`, `.edus-monitor-state.json`, logs, screenshots, and caches out of Git.
- Work in the current checkout without a worktree; do not push or change `origin` without explicit user authorization.

## Authentication Circuit-Breaker Update

- Login and CAPTCHA recognition are automatic. Each confirmed EDUS rejection uses one of at most three attempts, and every retry fetches a fresh CAPTCHA.
- The third confirmed rejection opens `auth_paused`, sends one pause notification, and blocks all browser, availability, slot, and email work.
- `auth-status` is checked before browser navigation; `auth-failed` records only confirmed login rejections, while generic network and browser failures use `error`.
- Only `python -m edus_monitor.cli resume-auth`, after the active lease releases, clears the pause. A successful login never clears a paused circuit.
- User confirmation remains required immediately before final appointment reservation, not for login or CAPTCHA handling.

---

### Task 1: Schedule Guard and Slot Model

**Files:**
- Create: `pyproject.toml`
- Create: `src/edus_monitor/__init__.py`
- Create: `src/edus_monitor/model.py`
- Create: `src/edus_monitor/schedule.py`
- Create: `tests/test_schedule.py`

**Interfaces:**
- Consumes: timezone-aware `datetime` values.
- Produces: `Slot(date, time, clinic, professional, fingerprint)` and `is_monitoring_window(now: datetime) -> bool`.

- [ ] **Step 1: Write the failing schedule tests**

```python
# tests/test_schedule.py
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from edus_monitor.schedule import is_monitoring_window


CR = ZoneInfo("America/Costa_Rica")


class MonitoringWindowTests(unittest.TestCase):
    def test_morning_window_boundaries(self):
        self.assertTrue(is_monitoring_window(datetime(2026, 8, 18, 5, 0, tzinfo=CR)))
        self.assertTrue(is_monitoring_window(datetime(2026, 8, 18, 7, 59, tzinfo=CR)))
        self.assertFalse(is_monitoring_window(datetime(2026, 8, 18, 8, 0, tzinfo=CR)))

    def test_evening_window_boundaries(self):
        self.assertTrue(is_monitoring_window(datetime(2026, 8, 18, 22, 0, tzinfo=CR)))
        self.assertTrue(is_monitoring_window(datetime(2026, 8, 18, 23, 59, tzinfo=CR)))
        self.assertFalse(is_monitoring_window(datetime(2026, 8, 19, 0, 0, tzinfo=CR)))

    def test_converts_other_timezones(self):
        utc = ZoneInfo("UTC")
        self.assertTrue(is_monitoring_window(datetime(2026, 8, 18, 11, 0, tzinfo=utc)))

    def test_rejects_naive_datetime(self):
        with self.assertRaises(ValueError):
            is_monitoring_window(datetime(2026, 8, 18, 5, 0))
```

- [ ] **Step 2: Run the tests and verify the import failure**

Run:

```powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_schedule -v
```

Expected: FAIL because `edus_monitor.schedule` does not exist.

- [ ] **Step 3: Add the package metadata, slot model, and schedule guard**

```toml
# pyproject.toml
[project]
name = "edus-appointment-monitor"
version = "0.1.0"
requires-python = ">=3.11"

[tool.setuptools]
package-dir = {"" = "src"}
```

```python
# src/edus_monitor/model.py
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Slot:
    date: str
    time: str
    clinic: str
    professional: str
    fingerprint: str
```

```python
# src/edus_monitor/schedule.py
from datetime import datetime, time
from zoneinfo import ZoneInfo


COSTA_RICA = ZoneInfo("America/Costa_Rica")
MORNING = (time(5, 0), time(8, 0))
EVENING = (time(22, 0), time(0, 0))


def is_monitoring_window(now: datetime) -> bool:
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    local_time = now.astimezone(COSTA_RICA).time().replace(tzinfo=None)
    return MORNING[0] <= local_time < MORNING[1] or local_time >= EVENING[0]
```

Create an empty `src/edus_monitor/__init__.py`.

- [ ] **Step 4: Run the schedule tests**

Run: `$env:PYTHONPATH='src'; python -m unittest tests.test_schedule -v`

Expected: 4 tests pass.

- [ ] **Step 5: Commit the schedule unit**

```powershell
git add pyproject.toml src/edus_monitor/__init__.py src/edus_monitor/model.py src/edus_monitor/schedule.py tests/test_schedule.py
git commit -m "Add EDUS monitoring schedule guard"
```

---

### Task 2: Private State, Deduplication, and Error Thresholds

**Files:**
- Modify: `.gitignore`
- Create: `src/edus_monitor/state.py`
- Create: `tests/test_state.py`

**Interfaces:**
- Consumes: SHA-256 slot fingerprints only; no appointment details.
- Produces: `MonitorState`, `StateStore.load()`, `StateStore.save(state)`, and state-transition methods returning whether a notification is due.

- [ ] **Step 1: Write failing state tests**

```python
# tests/test_state.py
import json
import tempfile
import unittest
from pathlib import Path

from edus_monitor.state import MonitorState, StateStore


class StateStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.path = Path(self.temp_dir.name) / "state.json"
        self.store = StateStore(self.path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_missing_file_returns_empty_state(self):
        self.assertEqual(self.store.load(), MonitorState())

    def test_only_fingerprints_and_counters_are_persisted(self):
        state = MonitorState(notified={"abc"}, auth_notice_sent=True, consecutive_errors=2)
        self.store.save(state)
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(set(payload), {"notified", "auth_notice_sent", "consecutive_errors"})

    def test_deduplicates_and_marks_fingerprints(self):
        state = MonitorState(notified={"old"})
        self.assertEqual(state.unseen(["old", "new"]), ["new"])
        state.mark_notified(["new"])
        self.assertEqual(state.unseen(["new"]), [])

    def test_auth_notice_is_sent_once_until_success(self):
        state = MonitorState()
        self.assertTrue(state.mark_auth_required())
        self.assertFalse(state.mark_auth_required())
        state.record_success()
        self.assertTrue(state.mark_auth_required())

    def test_error_notice_fires_only_on_third_consecutive_error(self):
        state = MonitorState()
        self.assertFalse(state.record_error())
        self.assertFalse(state.record_error())
        self.assertTrue(state.record_error())
        self.assertFalse(state.record_error())
        state.record_success()
        self.assertEqual(state.consecutive_errors, 0)
```

- [ ] **Step 2: Run the state tests and verify failure**

Run: `$env:PYTHONPATH='src'; python -m unittest tests.test_state -v`

Expected: FAIL because `edus_monitor.state` does not exist.

- [ ] **Step 3: Implement safe state transitions and atomic persistence**

```python
# src/edus_monitor/state.py
from dataclasses import dataclass, field
import json
from pathlib import Path


@dataclass
class MonitorState:
    notified: set[str] = field(default_factory=set)
    auth_notice_sent: bool = False
    consecutive_errors: int = 0

    def unseen(self, fingerprints: list[str]) -> list[str]:
        return [value for value in fingerprints if value not in self.notified]

    def mark_notified(self, fingerprints: list[str]) -> None:
        self.notified.update(fingerprints)

    def mark_auth_required(self) -> bool:
        notify = not self.auth_notice_sent
        self.auth_notice_sent = True
        return notify

    def record_error(self) -> bool:
        self.consecutive_errors += 1
        return self.consecutive_errors == 3

    def record_success(self) -> None:
        self.auth_notice_sent = False
        self.consecutive_errors = 0


class StateStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> MonitorState:
        if not self.path.exists():
            return MonitorState()
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return MonitorState(
            notified=set(data.get("notified", [])),
            auth_notice_sent=bool(data.get("auth_notice_sent", False)),
            consecutive_errors=int(data.get("consecutive_errors", 0)),
        )

    def save(self, state: MonitorState) -> None:
        payload = {
            "notified": sorted(state.notified),
            "auth_notice_sent": state.auth_notice_sent,
            "consecutive_errors": state.consecutive_errors,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.path)
```

Append these patterns to `.gitignore` without removing `.env`:

```gitignore
.edus-monitor-state.json
*.log
__pycache__/
```

- [ ] **Step 4: Run the state tests and privacy check**

Run:

```powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_state -v
rg -n "EDUS_CEDULA|EDUS_CLAVE|password|cookie" src tests
```

Expected: 5 tests pass; `rg` returns no credential-handling code.

- [ ] **Step 5: Commit the state unit**

```powershell
git add .gitignore src/edus_monitor/state.py tests/test_state.py
git commit -m "Add private monitor state tracking"
```

---

### Task 3: Sanitized Gmail Message Rendering

**Files:**
- Create: `src/edus_monitor/notifications.py`
- Create: `tests/test_notifications.py`

**Interfaces:**
- Consumes: `list[Slot]` and a sanitized diagnostic string.
- Produces: immutable `Email(subject: str, body: str)` values for availability, reauthentication, and repeated failures.

- [ ] **Step 1: Write failing notification tests**

```python
# tests/test_notifications.py
import unittest

from edus_monitor.model import Slot
from edus_monitor.notifications import availability_email, error_email, reauth_email


class NotificationTests(unittest.TestCase):
    def test_availability_email_contains_only_allowed_slot_fields(self):
        slot = Slot("21/08/2026", "06:30 A.M.", "Consultorio 2", "Profesional A", "hash")
        message = availability_email([slot])
        self.assertIn("Odontología", message.subject)
        self.assertIn("21/08/2026", message.body)
        self.assertIn("06:30 A.M.", message.body)
        self.assertIn("Consultorio 2", message.body)
        self.assertIn("Profesional A", message.body)
        self.assertNotIn("hash", message.body)

    def test_reauth_email_reports_automatic_retry(self):
        message = reauth_email()
        self.assertIn("automáticamente", message.body.lower())

    def test_error_email_sanitizes_control_characters_and_length(self):
        message = error_email("fallo\ncon\tcontroles " + "x" * 500)
        self.assertNotIn("\n", message.body.split("Detalle: ", 1)[1])
        self.assertLessEqual(len(message.body.split("Detalle: ", 1)[1]), 240)
```

- [ ] **Step 2: Run the notification tests and verify failure**

Run: `$env:PYTHONPATH='src'; python -m unittest tests.test_notifications -v`

Expected: FAIL because `edus_monitor.notifications` does not exist.

- [ ] **Step 3: Implement deterministic, sanitized messages**

```python
# src/edus_monitor/notifications.py
from dataclasses import dataclass
import re

from .model import Slot


@dataclass(frozen=True, slots=True)
class Email:
    subject: str
    body: str


def availability_email(slots: list[Slot]) -> Email:
    lines = ["Hay cupos nuevos de Odontología General:", ""]
    for slot in slots:
        lines.append(f"- {slot.date}, {slot.time}; {slot.clinic}; {slot.professional}")
    lines.extend(["", "Responda en la tarea de Codex para elegir un cupo. No se reservó ninguna cita."])
    return Email("EDUS: cupos de Odontología disponibles", "\n".join(lines))


def reauth_email() -> Email:
    return Email(
        "EDUS: reintentando acceso",
        "La sesión de EDUS expiró. El monitor volverá a intentar el acceso automáticamente.",
    )


def error_email(detail: str) -> Email:
    sanitized = re.sub(r"[\x00-\x1f\x7f]+", " ", detail).strip()[:240]
    return Email(
        "EDUS: el monitor falló tres veces",
        f"El monitor acumuló tres errores consecutivos. Revise la tarea de Codex. Detalle: {sanitized}",
    )
```

- [ ] **Step 4: Run the notification tests**

Run: `$env:PYTHONPATH='src'; python -m unittest tests.test_notifications -v`

Expected: 3 tests pass.

- [ ] **Step 5: Commit the notification unit**

```powershell
git add src/edus_monitor/notifications.py tests/test_notifications.py
git commit -m "Add sanitized EDUS email notifications"
```

---

### Task 4: State CLI and Agent Runbook

**Files:**
- Create: `src/edus_monitor/cli.py`
- Create: `tests/test_cli.py`
- Create: `EDUS-Monitor-Runbook.md`
- Modify: `README.md`

**Interfaces:**
- Consumes: hash-only CLI arguments and `EDUS_MONITOR_STATE` path.
- Produces: JSON decisions for the agent: unseen hashes and `notify` booleans.
- The runbook consumes those decisions and invokes Browser/Gmail; it never invokes a booking without confirmation.

- [ ] **Step 1: Write failing CLI tests**

```python
# tests/test_cli.py
import io
import json
import tempfile
import unittest
from pathlib import Path

from edus_monitor.cli import main


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.state = Path(self.temp_dir.name) / "state.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def call(self, *args):
        output = io.StringIO()
        code = main(["--state", str(self.state), *args], stdout=output)
        return code, json.loads(output.getvalue())

    def test_diff_and_mark_round_trip(self):
        _, first = self.call("diff", "a", "b")
        self.assertEqual(first, {"unseen": ["a", "b"]})
        self.call("mark", "a")
        _, second = self.call("diff", "a", "b")
        self.assertEqual(second, {"unseen": ["b"]})

    def test_auth_required_notifies_once(self):
        self.assertTrue(self.call("auth-required")[1]["notify"])
        self.assertFalse(self.call("auth-required")[1]["notify"])

    def test_third_error_notifies(self):
        self.assertFalse(self.call("error")[1]["notify"])
        self.assertFalse(self.call("error")[1]["notify"])
        self.assertTrue(self.call("error")[1]["notify"])
```

- [ ] **Step 2: Run the CLI tests and verify failure**

Run: `$env:PYTHONPATH='src'; python -m unittest tests.test_cli -v`

Expected: FAIL because `edus_monitor.cli` does not exist.

- [ ] **Step 3: Implement the hash-only state CLI**

```python
# src/edus_monitor/cli.py
import argparse
import json
from pathlib import Path
import sys

from .state import StateStore


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser()
    result.add_argument("--state", type=Path, default=Path(".edus-monitor-state.json"))
    commands = result.add_subparsers(dest="command", required=True)
    commands.add_parser("diff").add_argument("fingerprints", nargs="+")
    commands.add_parser("mark").add_argument("fingerprints", nargs="+")
    commands.add_parser("auth-required")
    commands.add_parser("success")
    commands.add_parser("error")
    return result


def main(argv=None, stdout=None) -> int:
    args = parser().parse_args(argv)
    stdout = stdout or sys.stdout
    store = StateStore(args.state)
    state = store.load()
    if args.command == "diff":
        response = {"unseen": state.unseen(args.fingerprints)}
    elif args.command == "mark":
        state.mark_notified(args.fingerprints)
        store.save(state)
        response = {"marked": len(args.fingerprints)}
    elif args.command == "auth-required":
        response = {"notify": state.mark_auth_required()}
        store.save(state)
    elif args.command == "success":
        state.record_success()
        store.save(state)
        response = {"ok": True}
    else:
        response = {"notify": state.record_error()}
        store.save(state)
    stdout.write(json.dumps(response) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run CLI tests and the full suite**

Run:

```powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_cli -v
$env:PYTHONPATH='src'; python -m unittest discover -s tests -v
```

Expected: CLI tests pass; all 15 tests pass.

- [ ] **Step 5: Write the exact agent runbook**

Create `EDUS-Monitor-Runbook.md` with these mandatory sections and instructions:

```markdown
# EDUS Odontology Monitor Runbook

## Guardrails
- Read `.env` locally without printing values.
- Use only the official EDUS URL and the connected Gmail integration.
- Never email credentials or unrelated patient data.
- Never select or confirm a slot until the user chooses it and confirms at action time.

## Scheduled Check
1. Acquire the lease and exit silently unless local time is inside an approved window. In the `try` block, run `python -m edus_monitor.cli auth-status` before any browser work.
2. If `paused` is true, perform no browser, availability, slot, or email work; release the lease in `finally` and exit silently.
3. Reuse the existing Chrome EDUS tab without inspecting browser storage. If login is needed, make no more than `attempts_remaining` automatic attempts and fetch a fresh CAPTCHA for every attempt.
4. After each explicit EDUS login rejection, renew the lease and run `python -m edus_monitor.cli auth-failed`.
5. When `auth-failed` returns `paused: true`, stop the entire workflow. Send `reauth_email()` only when that response also has `notify: true`, then release the lease in `finally`.
6. On successful login, run `python -m edus_monitor.cli success` and continue availability monitoring without an approval checkpoint. Success never clears an already paused circuit; only `resume-auth` does.
7. Count network and browser failures through `error`, not `auth-failed`.
8. Open the account holder appointment form and select service `27` and specialty `27055`.
9. Read visible slot fields and compute SHA-256 fingerprints in memory. Pass only hashes to `python -m edus_monitor.cli diff`.
10. If there are no unseen hashes, run `python -m edus_monitor.cli success` and stop silently.
11. Render an availability email for unseen slots and send it only to `gilbertmg@gmail.com`.
12. After Gmail reports success, run `python -m edus_monitor.cli mark <hashes>` and then `success`.
13. On sanitized failures, run `error`; email only when its `notify` value is true.

## User-Approved Reservation
Reopen the table, verify the chosen slot still exists, show its current details, and request confirmation immediately before clicking the final reservation control.
```

- [ ] **Step 6: Update README monitoring instructions**

Add a concise section linking `EDUS-Monitor-Runbook.md`, listing the two windows and explaining that Gmail alerts do not reserve appointments. Include the test command and state that final booking confirmation requires the user.

- [ ] **Step 7: Validate documentation and commit**

Run:

```powershell
rg -n "gilbertmg@gmail.com|05:00|22:00|Never|Nunca|automated|automatizado" EDUS-Monitor-Runbook.md README.md
git diff --check
```

Expected: scheduling, automated authentication, and reservation guardrails appear, and `git diff --check` exits 0.

```powershell
git add src/edus_monitor/cli.py tests/test_cli.py EDUS-Monitor-Runbook.md README.md
git commit -m "Add EDUS monitor runbook and state CLI"
```

---

### Task 5: Read-Only Integration Trial and Heartbeat Activation

**Files:**
- Verify: `.env`
- Verify: `.gitignore`
- Verify: all implementation and documentation files
- External state: Chrome EDUS session, Gmail integration, Codex heartbeat schedules

**Interfaces:**
- Consumes: the tested package and `EDUS-Monitor-Runbook.md`.
- Produces: one labeled test email and two active schedule windows attached to this task.

- [ ] **Step 1: Run the complete local verification**

Run:

```powershell
$env:PYTHONPATH='src'; python -m unittest discover -s tests -v
git diff --check
git check-ignore .env .edus-monitor-state.json
git status --short
```

Expected: 15 tests pass; diff check succeeds; both private files are ignored; only intended files are modified or untracked.

- [ ] **Step 2: Perform a read-only EDUS browser trial**

Follow the runbook once without scheduling. Run the automated login flow, open the account holder form, select Odontology General, and read availability. Do not click any slot or reservation control.

- [ ] **Step 3: Send and verify one labeled Gmail test**

Send to `gilbertmg@gmail.com` with subject `PRUEBA — Monitor EDUS Odontología` and body stating that it is a configuration test and no appointment was reserved. Confirm the Gmail integration reports successful delivery before proceeding.

- [ ] **Step 4: Create the heartbeat schedules**

Use the Codex automation capability to attach recurring heartbeats to this task. Configure five-minute recurrence for 05:00–07:59 and 22:00–23:59 in `America/Costa_Rica`. Each heartbeat must instruct Codex to read and execute `EDUS-Monitor-Runbook.md`, remain silent when no notification is due, and never reserve without action-time confirmation. Do not encode notification preferences in the automation prompt.

- [ ] **Step 5: Inspect the created automations**

Read back both schedules and verify task attachment, timezone, windows, recurrence, and enabled status. Disable and correct any schedule that can run outside the two approved windows.

- [ ] **Step 6: Verify repository boundaries**

Run:

```powershell
git status --short
git log --oneline -6
git remote -v
```

Expected: `.env`, state, and logs are absent from status; commits are local; `origin` remains unchanged.

- [ ] **Step 7: Request explicit push authorization**

Report test totals, the test-email result, automation schedules, and local commit hashes. Ask before changing `origin` to `https://github.com/gilbertmg/automatizacion-citas-edus-ccss` or pushing any branch.
