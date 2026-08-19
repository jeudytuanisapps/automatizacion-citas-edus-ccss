# Automatic Login Circuit Breaker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Limit fully automatic EDUS login to three failed attempts, pause the entire scheduled workflow on the third failure, notify once, and require an explicit `resume-auth` command before automatic monitoring can run again.

**Architecture:** Extend the existing hash-only `MonitorState` with a small persistent authentication circuit breaker. Expose its transitions through JSON-only CLI commands, then make the runbook check the circuit before every browser workflow and use the three-attempt budget for automatic CAPTCHA login. The existing renewable lease remains the single-flight boundary; standalone `resume-auth` acquires that lease before mutating state.

**Tech Stack:** Python 3.11+, standard-library `dataclasses`, `json`, `argparse`, `unittest`, Markdown operational documentation

**Spec:** `docs/superpowers/specs/2026-08-18-automatic-login-circuit-breaker-design.md`

## Global Constraints

- Login and CAPTCHA recognition are always automatic and never require per-login user approval.
- At most three confirmed EDUS login rejections are allowed per authorization cycle; every retry uses a fresh CAPTCHA.
- `auth_paused` blocks all browser navigation, availability checks, slot processing, and appointment email work.
- Only explicit `resume-auth` clears a paused circuit after user review; the next login remains automatic.
- Generic network/browser errors do not consume login attempts unless EDUS explicitly rejects the login.
- Persist only notification hashes, booleans, and counters; never persist credentials, CAPTCHA values, cookies, patient data, or appointment details.
- Preserve the requirement for current user confirmation immediately before a final appointment reservation.
- CLI output remains machine-readable JSON.

## File Map

- Modify `src/edus_monitor/state.py`: own authentication failure count, paused flag, state transitions, validation, backward-compatible loading, and persistence.
- Modify `tests/test_state.py`: prove the circuit breaker transition table and persistence behavior.
- Modify `src/edus_monitor/cli.py`: expose `auth-status`, `auth-failed`, and lease-protected `resume-auth`.
- Modify `tests/test_cli.py`: prove the JSON contracts and busy-resume behavior.
- Modify `src/edus_monitor/notifications.py`: describe the three failures, total job pause, explicit resume, and automatic next login without leaking secrets.
- Modify `tests/test_notifications.py`: protect the new user-visible contract and reject manual-login instructions.
- Modify `EDUS-Monitor-Runbook.md`: make the circuit check a wall before browser work and specify the three-attempt automatic login loop.
- Modify `EDUS-Citas-Automation-Guide.md`: replace 20-30 retry guidance with the three-attempt circuit-breaker rule.
- Modify `README.md`: summarize pause/resume semantics and automatic login behavior.
- Modify `AGENTS.md`: remove obsolete supervised-CAPTCHA guidance while preserving the no-reservation test guardrail.
- Modify `docs/superpowers/specs/2026-08-18-edus-appointment-monitor-design.md`: point the original monitor design at the circuit-breaker behavior.
- Modify `docs/superpowers/plans/2026-08-18-edus-appointment-monitor.md`: remove obsolete unlimited/repeated-login operational steps.

---

### Task 1: Persistent Authentication Circuit Breaker

**Files:**
- Modify: `src/edus_monitor/state.py`
- Test: `tests/test_state.py`

**Interfaces:**
- Consumes: existing `MonitorState`, `StateStore.load()`, and `StateStore.save()`.
- Produces: `MonitorState.auth_failures: int`, `MonitorState.auth_paused: bool`, `attempts_remaining: int`, `record_auth_failure() -> bool`, and `resume_auth() -> None`.

- [ ] **Step 1: Write failing transition and persistence tests**

Add these tests to `StateStoreTests`:

```python
    def test_third_auth_failure_pauses_and_notifies_once(self):
        state = MonitorState()

        self.assertFalse(state.record_auth_failure())
        self.assertEqual(state.attempts_remaining, 2)
        self.assertFalse(state.record_auth_failure())
        self.assertEqual(state.attempts_remaining, 1)
        self.assertTrue(state.record_auth_failure())
        self.assertTrue(state.auth_paused)
        self.assertEqual(state.attempts_remaining, 0)

        self.assertFalse(state.record_auth_failure())
        self.assertEqual(state.auth_failures, 3)

    def test_resume_resets_auth_circuit(self):
        state = MonitorState(auth_notice_sent=True, auth_failures=3, auth_paused=True)

        state.resume_auth()

        self.assertFalse(state.auth_paused)
        self.assertEqual(state.auth_failures, 0)
        self.assertEqual(state.attempts_remaining, 3)
        self.assertFalse(state.auth_notice_sent)

    def test_success_does_not_clear_paused_auth_circuit(self):
        state = MonitorState(auth_notice_sent=True, auth_failures=3, auth_paused=True)

        state.record_success()

        self.assertTrue(state.auth_paused)
        self.assertEqual(state.auth_failures, 3)
        self.assertTrue(state.auth_notice_sent)

    def test_auth_circuit_round_trips_without_sensitive_state(self):
        state = MonitorState(
            notified={FINGERPRINT_ABC},
            auth_notice_sent=True,
            auth_failures=3,
            auth_paused=True,
            consecutive_errors=2,
        )
        self.store.save(state)

        self.assertEqual(self.store.load(), state)
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(
            set(payload),
            {
                "notified",
                "auth_notice_sent",
                "auth_failures",
                "auth_paused",
                "consecutive_errors",
            },
        )

    def test_old_state_defaults_to_closed_auth_circuit(self):
        self.path.write_text(
            json.dumps(
                {
                    "notified": [FINGERPRINT_ABC],
                    "auth_notice_sent": False,
                    "consecutive_errors": 1,
                }
            ),
            encoding="utf-8",
        )

        state = self.store.load()

        self.assertEqual(state.auth_failures, 0)
        self.assertFalse(state.auth_paused)

    def test_malformed_auth_circuit_recovers_to_empty_state(self):
        malformed = (
            {"auth_failures": -1, "auth_paused": False},
            {"auth_failures": 4, "auth_paused": True},
            {"auth_failures": True, "auth_paused": False},
            {"auth_failures": 3, "auth_paused": False},
            {"auth_failures": 2, "auth_paused": True},
        )
        for payload in malformed:
            with self.subTest(payload=payload):
                self.path.write_text(json.dumps(payload), encoding="utf-8")
                self.assertEqual(self.store.load(), MonitorState())
```

Update `test_only_fingerprints_and_counters_are_persisted` to expect the same five keys shown above.

- [ ] **Step 2: Run the new state tests and verify RED**

Run:

```powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_state.StateStoreTests -v
```

Expected: FAIL because `MonitorState` has no `record_auth_failure`, `resume_auth`, `auth_failures`, `auth_paused`, or `attempts_remaining`.

- [ ] **Step 3: Implement the state fields and transitions**

Extend `MonitorState` in `src/edus_monitor/state.py`:

```python
@dataclass
class MonitorState:
    notified: set[str] = field(default_factory=set)
    auth_notice_sent: bool = False
    auth_failures: int = 0
    auth_paused: bool = False
    consecutive_errors: int = 0

    def __post_init__(self) -> None:
        _validate_fingerprints(self.notified)
        if (
            not isinstance(self.auth_failures, int)
            or isinstance(self.auth_failures, bool)
            or not 0 <= self.auth_failures <= 3
            or not isinstance(self.auth_paused, bool)
            or self.auth_paused != (self.auth_failures == 3)
        ):
            raise ValueError("invalid authentication circuit state")

    @property
    def attempts_remaining(self) -> int:
        return 0 if self.auth_paused else 3 - self.auth_failures

    def record_auth_failure(self) -> bool:
        if self.auth_paused:
            return False
        self.auth_failures += 1
        if self.auth_failures < 3:
            return False
        self.auth_paused = True
        return self.mark_auth_required()

    def resume_auth(self) -> None:
        self.auth_failures = 0
        self.auth_paused = False
        self.auth_notice_sent = False

    def record_success(self) -> None:
        if not self.auth_paused:
            self.resume_auth()
        self.consecutive_errors = 0
```

In `StateStore.load()`, read `auth_failures = data.get("auth_failures", 0)` and `auth_paused = data.get("auth_paused", False)`, validate their primitive types and ranges, then pass both to `MonitorState`. Let an inconsistent paused/count pair raise `ValueError` and use the existing recovery handler.

In `StateStore.save()`, add both values to the JSON payload:

```python
            "auth_failures": state.auth_failures,
            "auth_paused": state.auth_paused,
```

- [ ] **Step 4: Run state tests and the complete suite**

Run:

```powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_state -v
$env:PYTHONPATH='src'; python -m unittest discover -s tests -v
```

Expected: all tests PASS.

- [ ] **Step 5: Commit the state circuit breaker**

```powershell
git add src/edus_monitor/state.py tests/test_state.py
git diff --cached --check
git commit -m "Add login circuit breaker state"
```

---

### Task 2: Authentication Circuit CLI

**Files:**
- Modify: `src/edus_monitor/cli.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `MonitorState.attempts_remaining`, `record_auth_failure()`, `resume_auth()`, `StateStore`, and `StateLock` from Task 1.
- Produces: JSON commands `auth-status`, `auth-failed`, and `resume-auth`; preserves `success`, `auth-required`, and existing commands.

- [ ] **Step 1: Write failing CLI contract tests**

Add to `CliTests`:

```python
    def test_auth_failures_open_circuit_on_third_rejection(self):
        self.assertEqual(
            self.call("auth-status")[1],
            {"paused": False, "attempts_remaining": 3},
        )
        self.assertEqual(
            self.call("auth-failed")[1],
            {"failures": 1, "attempts_remaining": 2, "paused": False, "notify": False},
        )
        self.call("auth-failed")
        self.assertEqual(
            self.call("auth-failed")[1],
            {"failures": 3, "attempts_remaining": 0, "paused": True, "notify": True},
        )
        self.assertEqual(
            self.call("auth-failed")[1],
            {"failures": 3, "attempts_remaining": 0, "paused": True, "notify": False},
        )

    def test_resume_auth_waits_for_active_scheduled_owner(self):
        for _ in range(3):
            self.call("auth-failed")
        token = self.call("acquire")[1]["token"]

        self.assertEqual(self.call("resume-auth")[1], {"resumed": False})
        self.assertTrue(self.call("auth-status")[1]["paused"])

        self.assertEqual(self.call("release", token)[1], {"released": True})
        self.assertEqual(self.call("resume-auth")[1], {"resumed": True})
        self.assertEqual(
            self.call("auth-status")[1],
            {"paused": False, "attempts_remaining": 3},
        )

    def test_success_does_not_clear_paused_auth_circuit(self):
        for _ in range(3):
            self.call("auth-failed")

        self.assertEqual(self.call("success")[1], {"ok": True})
        self.assertEqual(
            self.call("auth-status")[1],
            {"paused": True, "attempts_remaining": 0},
        )
```

- [ ] **Step 2: Run the CLI tests and verify RED**

Run:

```powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_cli.CliTests.test_auth_failures_open_circuit_on_third_rejection tests.test_cli.CliTests.test_resume_auth_waits_for_active_scheduled_owner tests.test_cli.CliTests.test_success_does_not_clear_paused_auth_circuit -v
```

Expected: argparse exits with an invalid-command error for `auth-status`.

- [ ] **Step 3: Implement the CLI commands**

Register the commands in `parser()`:

```python
    commands.add_parser("auth-status")
    commands.add_parser("auth-failed")
    commands.add_parser("resume-auth")
```

Add these branches in `main()` before the existing `auth-required` branch:

```python
    elif args.command == "auth-status":
        state = store.load()
        response = {
            "paused": state.auth_paused,
            "attempts_remaining": state.attempts_remaining,
        }
    elif args.command == "auth-failed":
        state = store.load()
        notify = state.record_auth_failure()
        store.save(state)
        response = {
            "failures": state.auth_failures,
            "attempts_remaining": state.attempts_remaining,
            "paused": state.auth_paused,
            "notify": notify,
        }
    elif args.command == "resume-auth":
        lock = StateLock(args.state)
        token = lock.acquire()
        if token is None:
            response = {"resumed": False}
        else:
            try:
                state = store.load()
                state.resume_auth()
                store.save(state)
                response = {"resumed": True}
            finally:
                lock.release(token)
```

Do not remove `auth-required`; it remains a compatibility command but is no longer used by the scheduled runbook.

- [ ] **Step 4: Run CLI tests and the complete suite**

Run:

```powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_cli -v
$env:PYTHONPATH='src'; python -m unittest discover -s tests -v
```

Expected: all tests PASS and every command emits one JSON object.

- [ ] **Step 5: Commit the CLI contract**

```powershell
git add src/edus_monitor/cli.py tests/test_cli.py
git diff --cached --check
git commit -m "Expose login circuit breaker commands"
```

---

### Task 3: Pause Notification and Operational Flow

**Files:**
- Modify: `src/edus_monitor/notifications.py`
- Modify: `tests/test_notifications.py`
- Modify: `EDUS-Monitor-Runbook.md`
- Modify: `EDUS-Citas-Automation-Guide.md`
- Modify: `README.md`
- Modify: `AGENTS.md`
- Modify: `docs/superpowers/specs/2026-08-18-edus-appointment-monitor-design.md`
- Modify: `docs/superpowers/plans/2026-08-18-edus-appointment-monitor.md`

**Interfaces:**
- Consumes: `auth-status`, `auth-failed`, `resume-auth`, and `success` from Task 2.
- Produces: a privacy-safe `reauth_email()` for the open circuit and an executable scheduled workflow with a hard `auth_paused` wall.

- [ ] **Step 1: Write the failing notification test**

Replace the current reauthentication test with:

```python
    def test_reauth_email_explains_total_pause_and_automatic_resume_login(self):
        message = reauth_email()
        body = message.body.lower()

        self.assertIn("tres", body)
        self.assertIn("pausado por completo", body)
        self.assertIn("resume-auth", body)
        self.assertIn("automático", body)
        self.assertIn("no requieren su aprobación", body)
        self.assertIn("no envíe su clave", body)
        self.assertNotIn("manual", body)
        self.assertNotIn("complete el captcha", body)
```

- [ ] **Step 2: Run the notification test and verify RED**

Run:

```powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_notifications.NotificationTests.test_reauth_email_explains_total_pause_and_automatic_resume_login -v
```

Expected: FAIL because the current email does not mention three attempts, a total pause, or `resume-auth`.

- [ ] **Step 3: Implement the pause email**

Replace `reauth_email()` with:

```python
def reauth_email() -> Email:
    return Email(
        "[CITA EDUS] login pausado tras 3 intentos",
        "El login automático de EDUS falló tres veces y el scheduled job quedó pausado por completo. "
        "Mientras esté pausado no se intentará iniciar sesión ni se revisarán citas. "
        "Revise el acceso y, cuando autorice reanudar el job, ejecute "
        "`python -m edus_monitor.cli resume-auth`. "
        "El siguiente login y el reconocimiento del CAPTCHA serán automáticos; no requieren su aprobación. "
        "No envíe su clave ni el CAPTCHA por correo.",
    )
```

- [ ] **Step 4: Rewrite the scheduled authentication section**

Update `EDUS-Monitor-Runbook.md` so its ordered flow states exactly:

1. Acquire the lease and exit outside the configured time windows as today.
2. Run `python -m edus_monitor.cli auth-status` before browser navigation.
3. If `paused` is true, perform no browser, availability, slot, or email work; release the lease in `finally` and exit silently.
4. If login is needed, make no more than `attempts_remaining` fully automatic attempts and fetch a new CAPTCHA for each attempt.
5. After each explicit login rejection, renew the lease and run `python -m edus_monitor.cli auth-failed`.
6. If the response has `paused: true`, stop the entire workflow. Send `reauth_email()` only when `notify: true`, then release in `finally`.
7. On successful login, run `success` and continue availability monitoring without an approval checkpoint.
8. Count network/browser failures through `error`, not `auth-failed`.

In the resume section, state that the user runs:

```powershell
$env:PYTHONPATH='src'; python -m edus_monitor.cli resume-auth
```

If it returns `resumed: false`, wait for the active run to release its lease and retry. Make explicit that the next login is automatic and that user authorization applies only to restarting the scheduled job.

- [ ] **Step 5: Remove obsolete retry and approval guidance everywhere**

Update `EDUS-Citas-Automation-Guide.md` at every retry reference:

- Replace “20-30 intentos” and the 30-40% retry recommendation with a strict maximum of three confirmed login attempts.
- Require a fresh CAPTCHA on every retry.
- State that the third failed attempt opens `auth_paused`, sends one email, and blocks the entire monitor until `resume-auth`.
- Keep CAPTCHA recognition and submission automatic; remove any manual/supervised/per-login approval wording.
- Keep final appointment reservation approval unchanged.

Update `AGENTS.md`, `README.md`, the original monitor spec, and the original implementation plan to summarize the same three-attempt wall and explicit scheduled-job resume. Ensure none says that the user completes, reads, approves, or submits a CAPTCHA. Preserve the `AGENTS.md` rule that browser, Gmail, and authentication tests must not reserve appointments.

- [ ] **Step 6: Run focused and full verification**

Run:

```powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_notifications -v
$env:PYTHONPATH='src'; python -m unittest discover -s tests -v
rg -n -i "20-30|manual.*captcha|captcha.*manual|supervis.*captcha|captcha.*supervis|complete el captcha|approval.*captcha|captcha.*approval" AGENTS.md README.md EDUS-Monitor-Runbook.md EDUS-Citas-Automation-Guide.md docs/superpowers/specs/2026-08-18-edus-appointment-monitor-design.md
rg -n "auth-status|auth-failed|resume-auth|three|tres|auth_paused|pausado por completo" README.md EDUS-Monitor-Runbook.md EDUS-Citas-Automation-Guide.md src tests docs
git diff --check
```

Expected: all tests PASS; the obsolete-guidance search has no directive matches; the circuit-breaker search finds the implementation, tests, and operational instructions; `git diff --check` exits 0.

- [ ] **Step 7: Commit notification and operational documentation**

```powershell
git add src/edus_monitor/notifications.py tests/test_notifications.py EDUS-Monitor-Runbook.md EDUS-Citas-Automation-Guide.md README.md AGENTS.md docs/superpowers/specs/2026-08-18-edus-appointment-monitor-design.md docs/superpowers/plans/2026-08-18-edus-appointment-monitor.md
git diff --cached --check
git commit -m "Pause monitor after failed automatic logins"
```

---

### Task 4: Final Integration and Full-System Verification

**Files:**
- Verify: all files changed by Tasks 1-3

**Interfaces:**
- Consumes: complete authentication circuit breaker and operational workflow.
- Produces: fresh evidence that the repository is internally consistent and that the complete live monitor works through automatic login, read-only availability inspection, and sanitized notification without reserving an appointment.

- [ ] **Step 1: Exercise the CLI state machine with disposable state**

Run:

```powershell
$env:PYTHONPATH='src'
$env:EDUS_MONITOR_STATE=Join-Path $env:TEMP 'edus-auth-circuit-verification.json'
python -m edus_monitor.cli auth-status
python -m edus_monitor.cli auth-failed
python -m edus_monitor.cli auth-failed
python -m edus_monitor.cli auth-failed
python -m edus_monitor.cli auth-status
python -m edus_monitor.cli resume-auth
python -m edus_monitor.cli auth-status
```

Expected JSON progression: three remaining; then two, one, and zero; paused true after the third failure; `resumed: true`; finally paused false with three remaining. Inspect the disposable JSON and confirm it contains only the five approved state keys. Remove only that explicit disposable file and its adjacent lock/mutex files after verifying their resolved paths remain under `$env:TEMP`.

- [ ] **Step 2: Run all repository verification commands**

Run:

```powershell
$env:PYTHONPATH='src'; python -m unittest discover -s tests -v
git diff --check
git status --short
```

Expected: all tests PASS, whitespace validation succeeds, and status contains only intended repository changes.

- [ ] **Step 3: Run the live read-only full-system trial**

Follow `EDUS-Monitor-Runbook.md` against the official EDUS site using the configured local `.env` without printing secrets:

1. Use a disposable `EDUS_MONITOR_STATE` path under `$env:TEMP` and acquire the normal renewable lease.
2. Verify `auth-status` permits execution before any browser action.
3. Run the fully automatic login and CAPTCHA-recognition loop, using a fresh CAPTCHA for each attempt and recording every explicit rejection with `auth-failed`.
4. If login succeeds, call `success`, navigate to the existing Odontología General availability view, and inspect it without selecting or reserving any slot.
5. Send one clearly labeled `[CITA EDUS] PRUEBA` email containing no credentials, CAPTCHA text, patient data, or real appointment details, and state that no appointment was reserved.
6. If the third login attempt fails, verify `auth-status` returns `paused: true`, verify no availability/browser work occurs afterward, send the single pause notification when `notify: true`, and end the trial without bypassing `auth_paused`.
7. Release the lease in `finally` and inspect the disposable state to confirm it contains only approved hashes, booleans, and counters.

Expected: either the authenticated read-only path and sanitized test email complete, or three explicit login rejections open the circuit and prove the total workflow is blocked. No path selects or reserves an appointment.

- [ ] **Step 4: Request code review and address findings**

Use `superpowers:requesting-code-review` against the commits produced by Tasks 1-3. Fix all Critical and Important findings, rerun the complete suite and `git diff --check`, and record any intentionally deferred Minor findings in the handoff.

- [ ] **Step 5: Commit review fixes if needed**

```powershell
git add src/edus_monitor/state.py src/edus_monitor/cli.py src/edus_monitor/notifications.py tests/test_state.py tests/test_cli.py tests/test_notifications.py EDUS-Monitor-Runbook.md EDUS-Citas-Automation-Guide.md README.md AGENTS.md docs/superpowers/specs/2026-08-18-edus-appointment-monitor-design.md docs/superpowers/plans/2026-08-18-edus-appointment-monitor.md
git diff --cached --check
git commit -m "Harden automatic login pause flow"
```

If no fixes are needed, do not create an empty commit.
