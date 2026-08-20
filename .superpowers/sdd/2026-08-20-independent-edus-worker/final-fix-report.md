# Final Review Fix Report

Baseline: `3bcf743`

Scope: one local fix wave for the independent, one-shot EDUS worker. Work was
performed directly on the current branch without a worktree or subagent. No
live EDUS, Gmail, CAPTCHA, credential submission, slot selection, hold,
confirmation, or reservation action was performed.

## Findings addressed

1. Authentication success and completed-pass success are separate state
   transitions. `record_auth_success()` clears only the partial authentication
   circuit; `consecutive_errors` resets only after a completed no-slot,
   already-seen-slot, or successfully notified pass. Three authenticated read
   failures and three availability-sender failures now reach the generic error
   threshold.
2. A third confirmed rejection opens the circuit with
   `auth_notice_sent: false`. Sender failure or lease loss leaves the notice
   pending. A paused pass may resolve a sender and attempt only that notice;
   successful delivery is acknowledged by a token-fenced state update. Once
   acknowledged, the paused state performs no browser, availability,
   sender-resolution, or sender action.
3. `Email` embeds the non-configurable recipient `gilbertmg@gmail.com`, so all
   availability, pause, and generic-error notifications carry the same
   production boundary. Historical Task 4/Task 7 evidence now identifies
   `[CITA EDUS] PRUEBA` only as a separately constructed in-memory harness
   fixture; the production availability renderer uses
   `[CITA EDUS] cupos de Odontología disponibles`.
4. The Playwright adapter requires HTTPS, the exact `edus.ccss.sa.cr` host, and
   the default HTTPS port. It checks origin immediately after `goto`, again
   immediately before credential fill, and before treating an authenticated
   route as valid. Cross-origin navigation closes partial browser resources.
5. Login rejection classification no longer scans page-wide substrings. It
   reads only visible login alert/message elements and accepts a small set of
   exact normalized EDUS rejection phrases. Authenticated/instructional text
   containing `credenciales`, `incorrect`, or `rechazado` is not rejected.
6. Slot reading waits for specialty `27055` to appear after service `27`, waits
   for the PrimeFaces AJAX queue and refreshed table body, and maps normalized
   `Fecha`, `Hora`, `Consultorio`, and `Funcionario`/`Profesional` headers.
   `N°Cita` and action columns are ignored; an EDUS empty row returns no slots.
   No slot, hold, or reservation control is clicked.
7. `main()` passes the approved `EDUS_EMAIL_SENDER=package.module:factory`
   resolver into `run_once()` without invoking it. Resolution occurs only
   after lease acquisition and the acknowledged pause wall. Busy and fully
   paused runs leave arbitrary host factory code untouched; active runs remain
   fail-closed with sanitized `configuration_error` output.

The runbook, guide, README, repository instructions, and SDD task reports were
updated to describe the fixed recipient, pending-notice exception, lazy host
resolver, production subject, and CAPTCHA detection-and-stop boundary.

## TDD evidence

- State red phase: `python -m unittest tests.test_state -v` produced the
  expected missing-transition errors plus the pending-bit failure (23 tests;
  one failure and two errors). State/CLI green phase: 36 tests passed.
- Worker/notification red phase: the new retry, lease-loss, threshold, lazy
  resolver, recipient, and CAPTCHA-wording regressions failed against the
  baseline behavior. Green phase:
  `python -m unittest tests.test_worker tests.test_notifications -v` — 35
  tests passed.
- Browser red phase: `python -m unittest tests.test_playwright_browser -v`
  exposed foreign-origin authentication, page-wide rejection matches,
  positional six-column parsing, missing waits, and empty-row failure (23
  tests; eight failures and one error). Green phase: all 23 passed.

## Verification

- `python -m unittest discover -s tests -v` — 110 tests passed.
- `git diff --check` — exit 0, no whitespace errors.
- Repository status and diff were reviewed from baseline `3bcf743`; `.env`,
  credentials, state, lease tokens, browser artifacts, screenshots, cookies,
  and logs are absent from the change set.

## Residual minor concerns

- The pre-existing CAPTCHA detector's multi-match/mixed-visibility locator edge
  remains deferred. In Playwright strict mode it can conservatively turn a
  pass into `transient_error`; it does not advance login or fill credentials,
  so it is non-blocking for the security boundary.
- Exact EDUS labels, scoped rejection phrases, PrimeFaces queue behavior, and
  the availability table's accessible name remain unit-tested contract
  assumptions rather than live-site validation. Authorized pre-activation
  validation should remain read-only and must not reserve an appointment.
- Email delivery and state acknowledgement cannot be atomic across the host
  transport. If lease ownership is lost after delivery but before the
  acknowledgement, the notice remains pending and may be delivered again on a
  retry. This explicit at-least-once edge is safer than suppressing an
  undelivered pause notice.
