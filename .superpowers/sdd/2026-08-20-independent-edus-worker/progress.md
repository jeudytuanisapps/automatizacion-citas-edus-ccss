# SDD ledger — plan: docs/superpowers/plans/2026-08-20-independent-edus-worker.md

## Setup

- Workspace: `.superpowers/sdd/2026-08-20-independent-edus-worker/` (created manually because the bundled bash helper is unavailable in this Windows sandbox).
- Execution mode: subagent-driven, direct current branch, no worktree.
- Spec: `docs/superpowers/specs/2026-08-20-independent-edus-worker-design.md` (approved by user).
- Plan commit: `3952cf5`.

## Preflight conflict scan

| Scope | Shared interface/file | Finding | Ruling |
|---|---|---|---|
| Task 1 ↔ Task 5 | `state.py`, token-fenced mutations | Worker depends on `StateLock.update_state()` and required lease ownership. | Implement Task 1 first; Task 5 may not mutate state directly or use unfenced CLI calls. |
| Task 1 ↔ Task 6 | `cli.py`, worker entry point/runbook | Task 6 documents one-shot worker while CLI remains a compatibility/operator surface. | Keep scheduled mutators token-gated; document `resume-auth` as the only standalone circuit reset. |
| Task 2 ↔ Task 4 | `config.py`, official URL, Playwright factory | Adapter needs immutable settings and fixed official URL. | Task 2 owns configuration; Task 4 consumes it and must not duplicate credential loading. |
| Task 2 ↔ Task 5 | cadence/settings and worker orchestration | Worker must not sleep or enforce old time windows. | `CHECK_INTERVAL` is descriptive scheduler metadata; `run_once()` never calls sleep or rejects a time of day. |
| Task 3 ↔ Task 4 | `CaptchaObservation`, `LoginOutcome`, `BrowserSession` | Adapter must use the narrow seam and never expose challenge text. | Task 3 defines the public types; Task 4 implements only those methods and remains lazy-imported. |
| Task 3 ↔ Task 5 | browser protocol and fake sessions | Worker tests need a fake with no reservation capability. | Keep reservation outside `BrowserSession`; worker only calls `login`, `read_slots`, and `close`. |
| Task 4 ↔ Task 5 | browser factory/session lifecycle | Successful login must retain its session for the read-only query; failed sessions must close before retry. | Worker owns close/finally; adapter owns Playwright resources and returns one session per attempt. |
| Task 5 ↔ Task 6 | `worker.py`, `EmailSender`, `main()` | The repo has notification rendering but no Gmail transport implementation. | Keep `EmailSender` as an explicit host-integration port; the standalone entry point must fail closed if no transport is configured and never fake delivery. |
| Task 6 ↔ Task 7 | active docs, report, verification commands | Task 7 evidence must reflect the new 24/7 worker rather than the old live-browser attempt. | Record fake-browser evidence and live limitations without claiming real login, CAPTCHA solving, or reservation. |
| Task 1 | state/CLI tests vs implementation | Third rejection must notify even when a legacy notice flag is set; stale tokens must not mutate. | Add regression tests before implementation and preserve duplicate suppression only while already paused. |
| Task 2 | schedule/config/dependency files | Old window tests contradict the 24/7 requirement. | Replace boundary assertions with timezone validation plus always-eligible behavior. |
| Task 3 | observer/protocol files | CAPTCHA recognition could be misread as solving. | Detector returns only presence/coarse kind; no OCR answer, submission, screenshot, or stealth behavior. |
| Task 4 | Playwright adapter/tests | Live selectors are not safely verifiable in unit tests. | Test pure classification and resource cleanup with fakes; live use is documented but not exercised automatically. |
| Task 5 | worker tests vs auth wall | A paused state must prevent all downstream calls, while the third rejection permits exactly one pause email. | Treat initial paused as an absolute wall; allow only the newly-triggered pause notice after token renewal. |
| Task 6 | entry point/docs | A one-shot scheduler must not create an in-process 30-minute loop. | Require `--once`, no sleep, overlap disabled in Task Scheduler docs. |
| Task 7 | verification/report | Real credentials/CAPTCHA and live Gmail are security-sensitive external effects. | Use disposable fake state and recording sender; do not run live credential or CAPTCHA actions. |

## Decisions

- Ruling: the safe CAPTCHA boundary is detection plus clean stop, not automatic challenge solving — anti-bot bypass is outside the approved scope and could create account/security risk.
- Ruling: the worker uses an injected `EmailSender` port rather than inventing SMTP/Gmail credentials — the existing connected Gmail integration remains the transport authority, and adding a new secret store would expand scope.
- Ruling: CLI token arguments are validated at runtime and return JSON errors — machine-readable output is more important than argparse's default human text while preserving a hard requirement for scheduled mutations.

## Tasks

- [x] Task 1: Fence state mutations and harden the circuit edge case — commits `3952cf5..7bd9267`, review clean after fix round 1.
- [x] Task 2: Add 24/7 cadence and secret-safe worker configuration — commits `7bd9267..50b5bd8`, review clean (Minor coverage note deferred).
- [x] Task 3: Define the browser and CAPTCHA safety seams — commits `50b5bd8..a24dd4d`, review clean after fix round 1 (mixed-visibility locator edge deferred as Minor).
- [x] Task 4: Implement the lazy Playwright EDUS adapter — commits `a24dd4d..028719e`, review clean after fix rounds 1–2.
- [x] Task 5: Build the one-pass worker with the absolute auth wall — commits `028719e..789aebf`, review clean after fix round 1.
- [x] Task 6: Add the standalone entry point and scheduler/runbook documentation — commits `789aebf..e87727b`, review clean after fix round 1 (resolver edge coverage deferred as Minor).
- [x] Task 7: Full verification and SDD handoff — commit `f236805`, final
  deterministic verification and ledger reconciliation complete; existing
  per-task review packages show no outstanding Critical or Important finding.

## Final review fix wave

- Baseline: `3bcf743`.
- Execution: direct current branch, no worktree and no subagents, as explicitly
  required for the final review wave.
- [x] Split authentication success from completed-pass success so authenticated
  read and sender failures accumulate in the generic-error circuit.
- [x] Changed the third-rejection notice to pending state, added lease-fenced
  post-delivery acknowledgement, and allowed only pending-notice retry through
  the paused wall.
- [x] Embedded the fixed `gilbertmg@gmail.com` recipient in every production
  `Email` and corrected the historical `[CITA EDUS] PRUEBA` harness evidence.
- [x] Enforced the official HTTPS origin after navigation, before credential
  fill, and during authenticated-route classification.
- [x] Scoped rejection detection to exact login-error alert/message phrases.
- [x] Added dependent-option/AJAX waits and normalized header mapping for the
  six-column and empty EDUS availability tables without slot/action clicks.
- [x] Deferred host sender resolution until after lease acquisition and the
  acknowledged pause wall; active invalid configuration remains fail-closed.
- [x] Focused suites, the full 110-test suite, and `git diff --check` passed;
  detailed red/green evidence is in `final-fix-report.md`.
- No live EDUS, Gmail, CAPTCHA, credential submission, slot selection, hold,
  confirmation, or reservation action was performed.
- Final whole-branch review: findings fixed in `41c9176`; scoped re-review
  approved with no new Critical or Important breakage. Residual concerns are
  Minor and documented in `final-fix-report.md`.
