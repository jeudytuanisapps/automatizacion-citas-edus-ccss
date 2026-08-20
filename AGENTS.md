# Repository Guidelines

## Project Structure & Module Organization

Python code lives in `src/edus_monitor/`. `worker.py` exposes the one-shot monitor entry point, `state.py` persists hash-only notification state, `notifications.py` renders privacy-safe email content, and `cli.py` exposes state transitions. Unit tests mirror those modules under `tests/`. Operational instructions belong in `EDUS-Monitor-Runbook.md`; `EDUS-Citas-Automation-Guide.md` documents the read-only safety boundary, while `README.md` provides project-level onboarding. Design records and implementation plans are under `docs/superpowers/`.

## Build, Test, and Development Commands

The project uses Python 3.11+ and has no build step. From PowerShell, run:

```powershell
python -m pip install -e .
$env:PYTHONPATH='src'; python -m unittest discover -s tests -v
git diff --check
```

The install command supplies `tzdata` on fresh Windows environments. The second command runs all tests, and the last catches whitespace errors before committing. When experimenting with CLI state transitions, always set `EDUS_MONITOR_STATE` to an explicit disposable path first.

## Coding Style & Naming Conventions

Use four-space indentation, type hints, and small single-purpose Python modules. Follow `snake_case` for functions and variables, `PascalCase` for classes, and uppercase names for constants. Prefer immutable `@dataclass(frozen=True, slots=True)` value objects where appropriate. Keep CLI output machine-readable JSON and never place appointment details in CLI arguments or persisted state.

## Testing Guidelines

Tests use the standard-library `unittest` framework and follow `test_<behavior>` naming. Add boundary tests for schedules and regression tests for privacy, deduplication, malformed state, or authentication handoffs. Browser, Gmail, and authentication tests must not reserve appointments. Run the full suite after every change; no coverage threshold is configured.

## Commit & Pull Request Guidelines

History uses short imperative subjects such as `Add EDUS monitoring schedule guard` and `Harden EDUS reauthentication handoff`. Keep commits focused and avoid bundling local credentials or generated state. Pull requests should explain the behavior change, validation performed, and any live EDUS assumptions. Link relevant issues; include screenshots only when fully sanitized.

## Security & Configuration

Keep `EDUS_CEDULA` and `EDUS_CLAVE` only in the ignored `.env`. Invoke the monitor only as `python -m edus_monitor.worker --once [--state PATH] [--headless|--headed]`; Windows Task Scheduler runs it every **30 minutes**, **24/7**, with overlap disabled. CAPTCHA safety boundary: **detect and stop this pass without exposing the challenge.** Never capture, solve, fill, or submit it. After three confirmed login rejections, `auth_paused` blocks browser and availability work until the user explicitly runs `python -m edus_monitor.cli resume-auth`; only a pending pause notice may retry before its lease-fenced acknowledgement. Generic network or browser failures do not consume authentication attempts. The monitor never selects, confirms, or books an appointment. Every `Email` has the fixed recipient `gilbertmg@gmail.com`; delivery comes from the host-provided `EDUS_EMAIL_SENDER=package.module:factory`, which returns an `EmailSender`. Do not add configurable recipients, SMTP, or Gmail credentials to this repository. Recoverable statuses return zero; only configuration and unexpected unrecoverable errors are nonzero.
