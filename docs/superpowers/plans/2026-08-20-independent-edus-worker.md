# Independent EDUS Worker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a one-shot, read-only EDUS browser worker that can be scheduled every 30 minutes, 24/7, while preserving the three-rejection authentication wall and privacy guarantees.

**Architecture:** A Windows Task Scheduler trigger invokes `python -m edus_monitor.worker --once`; the process acquires a renewable lease, checks the authentication wall, delegates browser work to an injected Playwright adapter, and exits after one pass. State mutations are token-fenced, CAPTCHA challenges are detected but never bypassed or auto-submitted, and appointment actions remain outside the worker.

**Tech Stack:** Python 3.11+, standard-library `unittest`, Playwright (optional `worker` extra), Pillow only for optional local image inspection, official EDUS URL, hash-only JSON state, and the existing privacy-safe notification seam.

**Spec:** `docs/superpowers/specs/2026-08-20-independent-edus-worker-design.md`

## Global Constraints

- Run cadence is exactly one pass every 30 minutes, 24/7; the worker never sleeps between passes.
- `EDUS_CEDULA` and `EDUS_CLAVE` are read only from the process environment and are never printed, persisted, or emailed.
- The official URL is `https://edus.ccss.sa.cr/eduscitasweb/`; no alternate host, stealth mode, or anti-bot evasion is allowed.
- A CAPTCHA is detected and reported as `captcha_blocked`; its text is never logged or submitted automatically.
- Only explicit EDUS login rejections consume the three-attempt budget; network, browser, timeout, parsing, and CAPTCHA outcomes do not.
- `auth_paused` is an absolute wall for browser, availability, slot, and notification work, apart from the single third-rejection notice and lease cleanup.
- The worker may query Odontología General read-only and may not select, hold, or reserve a slot.
- Every state or email mutation must verify the active lease token immediately before the mutation.
- Unit tests use fake browser and mail ports, an explicit disposable state path, and no live EDUS traffic.
- Work is performed directly on the current branch; do not create a worktree.
- Every production change follows red-green-refactor TDD and ends with a focused commit.

## File Map

- Modify `src/edus_monitor/state.py`: add token-fenced state mutation and correct the legacy pause-notice edge case.
- Modify `src/edus_monitor/cli.py`: require a lease token for scheduled state mutations while retaining read-only and explicit resume commands.
- Modify `src/edus_monitor/schedule.py`: expose the 30-minute cadence and remove the old time-of-day gate.
- Create `src/edus_monitor/config.py`: immutable, non-secret worker settings and environment validation.
- Create `src/edus_monitor/captcha.py`: CAPTCHA observation value object and DOM-only detector.
- Create `src/edus_monitor/browser.py`: browser/session protocols and login outcome types.
- Create `src/edus_monitor/playwright_browser.py`: lazy Playwright implementation for official EDUS navigation and read-only slot extraction.
- Create `src/edus_monitor/worker.py`: one-pass orchestration, authentication retry loop, wall enforcement, and notification sequencing.
- Modify `src/edus_monitor/notifications.py`: expose the notification sender protocol and CAPTCHA-blocked/error messages without sensitive detail.
- Modify `pyproject.toml`: add the optional `worker` dependency extra for Playwright and Pillow.
- Modify `tests/test_state.py` and `tests/test_cli.py`: cover fencing, compatibility, and token-required commands.
- Create `tests/test_schedule.py` additions and `tests/test_config.py`: cover cadence and secret-safe configuration.
- Create `tests/test_captcha.py`, `tests/test_browser.py`, `tests/test_playwright_browser.py`, and `tests/test_worker.py`: cover fakes, browser classification, and all worker walls.
- Modify `EDUS-Monitor-Runbook.md`, `EDUS-Citas-Automation-Guide.md`, `README.md`, and `AGENTS.md`: document 24/7 scheduling, the worker command, token fencing, and the CAPTCHA safety boundary.

---

### Task 1: Fence state mutations and harden the circuit edge case

**Files:**
- Modify: `src/edus_monitor/state.py`
- Modify: `src/edus_monitor/cli.py`
- Test: `tests/test_state.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Produces `StateLock.update_state(token, store, mutate) -> tuple[bool, object | None]`. It verifies that `token` is the current, unexpired lease while holding the advisory mutex, loads the state, invokes `mutate`, saves atomically, and returns `(False, None)` without mutation when ownership is lost.
- Scheduled CLI mutators `mark`, `auth-failed`, `success`, and `error` consume a required `--token` argument and return a machine-readable ownership failure instead of mutating stale state. `auth-status`, `diff`, `acquire`, `renew`, `release`, `resume-auth`, and compatibility `auth-required` retain their read-only or explicit semantics.

- [ ] **Step 1: Write the failing state and CLI tests**

Add these behaviors before production changes:

~~~
def test_third_failure_notifies_even_when_legacy_notice_flag_is_set(self):
    state = MonitorState(auth_notice_sent=True)
    state.record_auth_failure()
    state.record_auth_failure()
    self.assertTrue(state.record_auth_failure())

def test_update_state_rejects_stale_token_without_writing(self):
    token = self.lock.acquire()
    replacement = StateLock(self.state_path, clock=lambda: self.now)
    self.now = 2_801.0
    replacement_token = replacement.acquire()
    self.assertIsNotNone(replacement_token)
    owned, result = self.lock.update_state(
        token,
        self.store,
        lambda state: state.record_error(),
    )
    self.assertFalse(owned)
    self.assertIsNone(result)
    self.assertEqual(self.store.load().consecutive_errors, 0)

def test_auth_failed_requires_current_lease_token(self):
    code, response = self.call("auth-failed")
    self.assertNotEqual(code, 0)
    self.assertIn("token", response["error"])
~~~

Use the existing deterministic clock and temporary state directory. The CLI test should invoke `main()` with an acquired token for the successful path and assert that a stale token returns `updated: false` without changing the JSON state.

- [ ] **Step 2: Run the focused tests and verify the expected failures**

Run:

~~~powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_state tests.test_cli -v
~~~

Expected: the new legacy-notice test fails because `record_auth_failure()` currently delegates to the already-set notice flag, and the fencing tests fail because `update_state()` and required CLI tokens do not yet exist.

- [ ] **Step 3: Implement the minimal token-fenced mutation**

In `StateLock`, add a generic `update_state()` using the existing `_advisory_mutex`, `_load_lease()`, `_token_matches()`, `StateStore.load()`, and `StateStore.save()`. Do not expose the token in state or logs. The final review correction makes the third-failure transition set `auth_paused=True` and leave `auth_notice_sent=False` as a pending-delivery bit. After a successful pause-notice delivery, acknowledge it only through a current-token `update_state()`; the existing early return while already paused suppresses further rejection transitions.

In `cli.py`, add a `--token` option to `mark`, `auth-failed`, `success`, and `error`. Validate it at runtime so a missing token returns JSON `{"error": "lease token required"}` with exit code `2`, rather than exposing argparse text. Route each command through `StateLock.update_state()` and return JSON such as `{"updated": false}` when the token is stale. Preserve `auth-required` only as an explicitly documented compatibility command.

- [ ] **Step 4: Run focused tests and the full suite**

~~~powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_state tests.test_cli -v
$env:PYTHONPATH='src'; python -m unittest discover -s tests -v
~~~

Expected: all focused and repository tests pass, including updated calls that acquire a lease before `mark`, `auth-failed`, `success`, or `error`.

- [ ] **Step 5: Commit the fenced circuit change**

~~~powershell
git add src/edus_monitor/state.py src/edus_monitor/cli.py tests/test_state.py tests/test_cli.py
git diff --cached --check
git commit -m "Fence scheduled EDUS state mutations"
~~~

---

### Task 2: Add 24/7 cadence and secret-safe worker configuration

**Files:**
- Modify: `src/edus_monitor/schedule.py`
- Modify: `pyproject.toml`
- Create: `src/edus_monitor/config.py`
- Modify: `tests/test_schedule.py`
- Create: `tests/test_config.py`

**Interfaces:**
- Produces `CHECK_INTERVAL = timedelta(minutes=30)` and `is_monitoring_window(now: datetime) -> bool`, which validates timezone awareness and returns `True` for every local time for backward-compatible callers.
- Produces `Credentials(cedula: str, clave: str)` with `repr=False` fields and `WorkerSettings(state_path, credentials, official_url, service_id, specialty_id, headless)`.
- Produces `WorkerSettings.from_environment(environ: Mapping[str, str] | None = None) -> WorkerSettings`, requiring non-empty `EDUS_CEDULA` and `EDUS_CLAVE`, defaulting state to `EDUS_MONITOR_STATE` or `.edus-monitor-state.json`, and never including credential values in exception text or `repr`.

- [ ] **Step 1: Write failing cadence and configuration tests**

~~~
def test_cadence_is_thirty_minutes(self):
    self.assertEqual(CHECK_INTERVAL, timedelta(minutes=30))

def test_every_timezone_aware_time_is_eligible(self):
    self.assertTrue(is_monitoring_window(datetime(2026, 8, 20, 2, tzinfo=CR)))
    self.assertTrue(is_monitoring_window(datetime(2026, 8, 20, 14, tzinfo=CR)))

def test_settings_read_credentials_without_exposing_them(self):
    settings = WorkerSettings.from_environment({
        "EDUS_CEDULA": "redacted-id",
        "EDUS_CLAVE": "redacted-secret",
        "EDUS_MONITOR_STATE": "C:/temp/edus.json",
    })
    self.assertEqual(settings.credentials.cedula, "redacted-id")
    self.assertNotIn("redacted-secret", repr(settings))

def test_missing_credentials_fail_without_echoing_values(self):
    with self.assertRaises(ConfigurationError) as context:
        WorkerSettings.from_environment({"EDUS_CEDULA": ""})
    self.assertNotIn("EDUS_CEDULA=", str(context.exception))
~~~

- [ ] **Step 2: Run the new tests to verify they fail**

~~~powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_schedule tests.test_config -v
~~~

Expected: `CHECK_INTERVAL`, `WorkerSettings`, and `ConfigurationError` are missing and the old morning/evening boundary assertions expose the behavior that must be replaced.

- [ ] **Step 3: Implement cadence, settings, and optional dependencies**

Replace the old window constants with `CHECK_INTERVAL`, retain timezone validation in `is_monitoring_window()`, and return `True` after validation. Add `config.py` with frozen, slotted dataclasses and `field(repr=False)` on both credential fields. Use the fixed official URL and service defaults `"27"` and `"27055"`.

Add this package metadata without forcing browser imports during state-only tests:

~~~toml
[project.optional-dependencies]
worker = [
    "playwright>=1.48",
    "Pillow>=10",
]
~~~

- [ ] **Step 4: Run focused tests and confirm no credential leakage**

~~~powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_schedule tests.test_config -v
rg -n "redacted-secret|EDUS_CLAVE" tests src/edus_monitor/config.py
~~~

Expected: all focused tests pass; the search finds only variable names and test assertions, never a literal secret in production output.

- [ ] **Step 5: Commit cadence and configuration**

~~~powershell
git add src/edus_monitor/schedule.py src/edus_monitor/config.py pyproject.toml tests/test_schedule.py tests/test_config.py
git diff --cached --check
git commit -m "Set EDUS worker cadence to thirty minutes"
~~~

---

### Task 3: Define the browser and CAPTCHA safety seams

**Files:**
- Create: `src/edus_monitor/captcha.py`
- Create: `src/edus_monitor/browser.py`
- Test: `tests/test_captcha.py`
- Test: `tests/test_browser.py`

**Interfaces:**
- Produces `CaptchaObservation(present: bool, kind: str = "unknown")` and `detect_captcha(page) -> CaptchaObservation` based only on visible DOM selectors/text markers; it never returns challenge text.
- Produces `LoginOutcome` values `AUTHENTICATED`, `REJECTED`, `CAPTCHA_BLOCKED`, and `TRANSIENT_ERROR`.
- Produces `LoginReport(outcome: LoginOutcome, captcha: CaptchaObservation | None = None)`.
- Produces `BrowserSession` protocol with `login(credentials: Credentials) -> LoginReport`, `read_slots(service_id: str, specialty_id: str) -> list[Slot]`, and `close() -> None`.
- Produces `BrowserFactory` protocol with `__call__() -> BrowserSession`.

- [ ] **Step 1: Write failing observer and protocol tests**

Create a page fake exposing only `locator(selector).count()` and `get_by_text(text).count()`. Assert that a page with a CAPTCHA marker returns `present=True`, a normal login page returns `present=False`, and no observation contains image text or a guessed answer. Add a fake session test that proves the protocol returns a `LoginReport` and a list of synthetic `Slot` values without a reservation method.

- [ ] **Step 2: Run focused tests and verify the expected failures**

~~~powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_captcha tests.test_browser -v
~~~

Expected: imports fail because the new modules and types do not exist.

- [ ] **Step 3: Implement the narrow safety seams**

Use immutable dataclasses and `typing.Protocol`. The detector may inspect selectors such as `[id*='captcha' i]`, `[name*='captcha' i]`, and visible text containing `captcha`, but it must return only a boolean and a coarse kind such as `"image"` or `"text"`. Do not add OCR submission code, stealth settings, screenshot output, or cookie access.

- [ ] **Step 4: Run the focused tests**

~~~powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_captcha tests.test_browser -v
~~~

Expected: all observer and protocol tests pass with no Playwright installation required.

- [ ] **Step 5: Commit the seams**

~~~powershell
git add src/edus_monitor/captcha.py src/edus_monitor/browser.py tests/test_captcha.py tests/test_browser.py
git diff --cached --check
git commit -m "Add safe EDUS browser interfaces"
~~~

---

### Task 4: Implement the lazy Playwright EDUS adapter

**Files:**
- Create: `src/edus_monitor/playwright_browser.py`
- Test: `tests/test_playwright_browser.py`

**Interfaces:**
- Produces `PlaywrightBrowserFactory(url: str, *, headless: bool = True) -> BrowserFactory` and a `PlaywrightBrowserSession` implementing `BrowserSession`.
- The factory lazily imports `playwright.sync_api.sync_playwright`, launches Chromium, opens the official URL, and returns a session whose `close()` always closes the context and browser.

- [ ] **Step 1: Write failing adapter tests around pure classification helpers**

Test pure functions that map sanitized page markers to outcomes:

~~~python
def test_captcha_marker_blocks_before_credentials_are_submitted(self):
    page = FakePage(captcha=True, rejection=False, authenticated=False)
    report = classify_login_page(page)
    self.assertEqual(report.outcome, LoginOutcome.CAPTCHA_BLOCKED)

def test_explicit_rejection_is_distinct_from_transient_failure(self):
    self.assertEqual(
        classify_login_page(FakePage(rejection=True)).outcome,
        LoginOutcome.REJECTED,
    )
    self.assertEqual(
        classify_exception(TimeoutError()).outcome,
        LoginOutcome.TRANSIENT_ERROR,
    )
~~~

Add a fake Playwright launcher test verifying that `close()` is called and no secret is written to the fake page log. Do not connect to EDUS.

- [ ] **Step 2: Run the tests to verify they fail**

~~~powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_playwright_browser -v
~~~

Expected: the adapter module and classification helpers are absent.

- [ ] **Step 3: Implement the minimal Playwright adapter**

Navigate only to `https://edus.ccss.sa.cr/eduscitasweb/`. On each new session, inspect the login DOM for a CAPTCHA before filling credentials. If no CAPTCHA is present, fill the identifier and password using label/role locators, click `Ingresar`, and classify only sanitized route/status markers as authenticated or explicitly rejected. Convert timeouts, browser crashes, and parsing exceptions to `TRANSIENT_ERROR`.

For the read-only path, select service `27` and specialty `27055`, wait for the visible availability table, parse only date/time/clinic/professional cells, and compute each fingerprint with `slot_fingerprint()` in memory. Never click a slot, hold button, or reservation control. Avoid screenshots and page-content logging after credentials are filled.

- [ ] **Step 4: Run adapter tests and verify lazy import behavior**

~~~powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_playwright_browser -v
~~~

Expected: tests pass even when Playwright is not installed because imports occur only when the factory is constructed; the test fake sees no credentials in logs and no reservation call.

- [ ] **Step 5: Commit the adapter**

~~~powershell
git add src/edus_monitor/playwright_browser.py tests/test_playwright_browser.py
git diff --cached --check
git commit -m "Add read-only Playwright EDUS adapter"
~~~

---

### Task 5: Build the one-pass worker with the absolute auth wall

**Files:**
- Create: `src/edus_monitor/worker.py`
- Modify: `src/edus_monitor/notifications.py`
- Test: `tests/test_worker.py`

**Interfaces:**
- Produces `EmailSender` protocol with `send(email: Email) -> None`; production integration supplies the connected Gmail transport, while tests use an in-memory sender.
- Produces `WorkerStatus` values `BUSY`, `PAUSED`, `AUTHENTICATED`, `AUTH_PAUSED`, `CAPTCHA_BLOCKED`, `NO_SLOTS`, `SLOTS_NOTIFIED`, `TRANSIENT_ERROR`, and `LEASE_LOST`.
- Produces `WorkerResult(status: WorkerStatus, attempts_used: int = 0, slots_seen: int = 0, notification_sent: bool = False)`.
- Produces `run_once(settings: WorkerSettings, browser_factory: BrowserFactory, sender: EmailSender | None = None, *, sender_factory: Callable[[], EmailSender] | None = None) -> WorkerResult`; production passes a lazy host resolver so busy and acknowledged-paused runs do not invoke host factory code.

- [ ] **Step 1: Write failing worker tests for every safety boundary**

Use `FakeBrowserFactory`, `FakeSession`, `RecordingSender`, a temporary `StateStore`, and a controllable `StateLock` clock. Create one concrete `unittest` method for each of these behaviors: `test_busy_lease_exits_before_browser_creation`, `test_paused_state_is_an_absolute_wall`, `test_successful_login_queries_odontology_without_reservation`, `test_first_and_second_rejections_retry_with_fresh_sessions`, `test_third_rejection_pauses_and_sends_one_sanitized_notice`, `test_captcha_blocks_without_consuming_auth_attempt`, `test_transient_browser_failure_does_not_consume_auth_attempt`, `test_lost_lease_stops_before_next_state_or_email_mutation`, and `test_unseen_synthetic_slot_is_emailed_and_marked_by_hash_only`.

Each fake session records `login`, `read_slots`, and `close` calls; it has no `reserve` method. Assert that `auth_paused` prevents browser and sender calls, that a CAPTCHA result leaves `auth_failures` unchanged, and that message bodies contain no credential, CAPTCHA, or patient fixture value.

- [ ] **Step 2: Run the worker tests to verify they fail**

~~~powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_worker -v
~~~

Expected: the worker module and result types are absent.

- [ ] **Step 3: Implement the lease-first orchestration**

Implement `run_once()` as a `try/finally` around one `StateLock` token. The sequence is:

~~~python
token = lock.acquire()
if token is None:
    return WorkerResult(WorkerStatus.BUSY)
try:
    state = store.load()
    if state.auth_paused:
        return WorkerResult(WorkerStatus.PAUSED)
    for attempt in range(state.attempts_remaining):
        if not lock.renew(token):
            return WorkerResult(WorkerStatus.LEASE_LOST, attempts_used=attempt)
        session = browser_factory()
        report = session.login(settings.credentials)
        if report.outcome is LoginOutcome.AUTHENTICATED:
            authenticated_session = session
            break
        session.close()
        # All circuit mutations use lock.update_state(token, store, callback).
~~~

On `REJECTED`, mutate with `record_auth_failure()`, renew immediately before a third-failure email, send `reauth_email()` only when the mutation returns `notify=True`, then renew and token-fence `acknowledge_auth_notice()`. Sender failure or lease loss leaves the notice pending for a paused/no-browser retry. On `CAPTCHA_BLOCKED`, close the session and return without changing auth counters. On `TRANSIENT_ERROR`, use `record_error()` through the token-fenced mutation and return without consuming an auth attempt.

After authentication, renew before `read_slots()`, mutate `record_auth_success()` only through the active token, and close the session in `finally`. That transition clears partial authentication state without resetting `consecutive_errors`. Fingerprint slots in memory, send `availability_email(unseen_slots)` only after a successful renewal, then renew again before token-fenced `mark_notified()` and full-pass `record_success()`. A zero-slot or already-seen-slot pass records full success and sends no email. No code path calls a reservation method.

- [ ] **Step 4: Add sanitized notification behavior and run focused tests**

Add a `captcha_blocked_email()` only if the host chooses to notify that outcome; its body may say that a CAPTCHA blocked this pass but must not include the challenge. Keep `reauth_email()` wording that the next login is automatic and no approval is needed. Run:

~~~powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_worker tests.test_notifications -v
~~~

Expected: all worker wall, retry, deduplication, and privacy tests pass.

- [ ] **Step 5: Commit the worker**

~~~powershell
git add src/edus_monitor/worker.py src/edus_monitor/notifications.py tests/test_worker.py tests/test_notifications.py
git diff --cached --check
git commit -m "Add independent EDUS monitoring worker"
~~~

---

### Task 6: Add the standalone entry point and scheduler/runbook documentation

**Files:**
- Modify: `src/edus_monitor/worker.py`
- Modify: `EDUS-Monitor-Runbook.md`
- Modify: `EDUS-Citas-Automation-Guide.md`
- Modify: `README.md`
- Modify: `AGENTS.md`
- Test: `tests/test_worker.py`

**Interfaces:**
- Produces `python -m edus_monitor.worker --once [--state PATH] [--headless|--headed]`, which loads `WorkerSettings` and invokes one pass without sleeping.
- Documents a Windows Task Scheduler trigger every 30 minutes, 24/7, with overlap disabled and a task action that supplies the environment without echoing secrets.

- [ ] **Step 1: Write failing CLI-entry and documentation regression tests**

Add a test that patches `run_once`, invokes `worker.main(["--once", "--state", "C:/temp/edus.json", "--headless"])`, and asserts exactly one call with no loop/sleep. Add text checks that the runbook contains `30 minutes`, `24/7`, `--once`, and the CAPTCHA safety boundary, and no longer instructs the old 05:00–08:00/22:00–00:00 gate or automatic CAPTCHA submission.

- [ ] **Step 2: Run the focused tests to verify they fail**

~~~powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_worker -v
~~~

Expected: the worker parser and new documentation wording are missing.

- [ ] **Step 3: Implement the one-shot entry point**

Parse `--once` as required, `--state` with the environment default, and mutually exclusive `--headless`/`--headed` flags. Load settings without printing credentials. Construct `PlaywrightBrowserFactory` lazily and pass the host `EmailSender` resolver into `run_once()` without invoking it; lease acquisition and the acknowledged pause wall precede resolution. Return exit code `0` for `BUSY`, `PAUSED`, `NO_SLOTS`, `CAPTCHA_BLOCKED`, or successful read-only passes, and a nonzero code only for configuration or unrecoverable worker errors. Emit only sanitized JSON status.

- [ ] **Step 4: Rewrite operational docs**

Update the runbook workflow to call the one-shot worker, state that scheduler cadence is 30 minutes 24/7, require no overlapping task instances, and describe the lease/token wall. Replace any instruction to solve or submit a CAPTCHA automatically with “detect and stop this pass without exposing the challenge.” Keep `resume-auth` as the only explicit action after the three-rejection pause. Update the general guide’s watchdog/dependency sections from old 5-minute windows and reservation language to the read-only worker. Update README and AGENTS with the same exact boundary and command.

- [ ] **Step 5: Run docs/entry tests and commit**

~~~powershell
$env:PYTHONPATH='src'; python -m unittest tests.test_worker -v
rg -n "05:00|08:00|22:00|submit.*CAPTCHA|solve.*CAPTCHA|cada 5|cada 30|24/7|--once" EDUS-Monitor-Runbook.md EDUS-Citas-Automation-Guide.md README.md AGENTS.md
git diff --check
git add src/edus_monitor/worker.py tests/test_worker.py EDUS-Monitor-Runbook.md EDUS-Citas-Automation-Guide.md README.md AGENTS.md
git commit -m "Document 24/7 independent EDUS scheduling"
~~~

Expected: only the new 30-minute/24-7 instructions and the explicit safety-boundary wording remain.

---

### Task 7: Full verification and SDD handoff

**Files:**
- Modify: `.superpowers/sdd/2026-08-18-automatic-login-circuit-breaker/task-4-report.md` only with sanitized test evidence.
- Review: `EDUS-Monitor-Runbook.md`, the new spec, and this plan.

- [ ] **Step 1: Run all automated checks with disposable state**

~~~powershell
$env:PYTHONPATH='src'
$disposableState = Join-Path $env:TEMP 'edus-independent-worker-verification.json'
$env:EDUS_MONITOR_STATE = $disposableState
python -m unittest discover -s tests -v
git diff --check
~~~

Expected: all tests pass, no test contacts EDUS, and the suite emits no credentials or CAPTCHA text.

- [ ] **Step 2: Run the deterministic end-to-end fake-browser trial**

Use `run_once()` with a scripted fake that returns authenticated, one synthetic Odontología General slot, and a `RecordingSender`. Assert the production renderer sends `[CITA EDUS] cupos de Odontología disponibles` through an `Email` whose fixed recipient is `gilbertmg@gmail.com`, the state contains only the five approved keys and a SHA-256 fingerprint, and no reservation call exists. Run a second pass with the same slot and assert no duplicate email. If `[CITA EDUS] PRUEBA` is used for separate harness evidence, construct and label it explicitly as a test-only fixture; do not attribute it to `availability_email()`.

- [ ] **Step 3: Verify circuit and wall transitions from the disposable path**

Use three scripted `REJECTED` outcomes, inspect only sanitized JSON (`auth_failures`, `auth_paused`, `attempts_remaining`, `notify`), confirm one pause email, then run `resume-auth` after the lease is released and confirm the budget returns to three. Do not print the token, credentials, CAPTCHA, or patient data. Remove only the explicit disposable JSON and adjacent lock/mutex files after resolving that each path is under `$env:TEMP`.

- [ ] **Step 4: Update the Task 4 report and perform final review**

Record the automated fake-browser results, the 24/7 cadence evidence, the absolute wall evidence, and any live-browser limitation without claiming a real login or CAPTCHA bypass. Use `superpowers:requesting-code-review` against all worker commits, address every Critical/Important finding, rerun the full suite and `git diff --check`, then update the SDD ledger with the final review outcome.

- [ ] **Step 5: Commit only the final sanitized evidence**

~~~powershell
git add .superpowers/sdd/2026-08-18-automatic-login-circuit-breaker/task-4-report.md
git diff --cached --check
git commit -m "Record independent worker verification"
~~~

Do not commit `.env`, disposable state, browser traces, screenshots, cookies, or generated logs.
