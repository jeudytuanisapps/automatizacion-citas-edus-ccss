# Repository Guidelines

## Project Structure & Module Organization

Python code lives in `src/edus_monitor/`. `schedule.py` defines the Costa Rica monitoring windows, `state.py` persists hash-only notification state, `notifications.py` renders privacy-safe email content, and `cli.py` exposes state transitions. Unit tests mirror those modules under `tests/`. Operational instructions belong in `EDUS-Monitor-Runbook.md`; `EDUS-Citas-Automation-Guide.md` remains the general EDUS skill, while `README.md` provides project-level onboarding. Design records and implementation plans are under `docs/superpowers/`.

## Build, Test, and Development Commands

The project uses Python 3.11+ and has no build step. From PowerShell, run:

```powershell
$env:PYTHONPATH='src'; python -m unittest discover -s tests -v
$env:PYTHONPATH='src'; python -m edus_monitor.cli success
git diff --check
```

The first command runs all tests. The second exercises a local state transition; use a disposable `EDUS_MONITOR_STATE` path when experimenting. The last command catches whitespace errors before committing.

## Coding Style & Naming Conventions

Use four-space indentation, type hints, and small single-purpose Python modules. Follow `snake_case` for functions and variables, `PascalCase` for classes, and uppercase names for constants. Prefer immutable `@dataclass(frozen=True, slots=True)` value objects where appropriate. Keep CLI output machine-readable JSON and never place appointment details in CLI arguments or persisted state.

## Testing Guidelines

Tests use the standard-library `unittest` framework and follow `test_<behavior>` naming. Add boundary tests for schedules and regression tests for privacy, deduplication, malformed state, or authentication handoffs. Browser, Gmail, and CAPTCHA tests must remain supervised and must not reserve appointments. Run the full suite after every change; no coverage threshold is configured.

## Commit & Pull Request Guidelines

History uses short imperative subjects such as `Add EDUS monitoring schedule guard` and `Harden EDUS reauthentication handoff`. Keep commits focused and avoid bundling local credentials or generated state. Pull requests should explain the behavior change, validation performed, and any live EDUS assumptions. Link relevant issues; include screenshots only when fully sanitized.

## Security & Configuration

Keep `EDUS_CEDULA` and `EDUS_CLAVE` only in the ignored `.env`. Never commit cookies, CAPTCHA images, patient or family data, appointment details, logs, or `.edus-monitor-state.json`. Every email subject must start with `[CITA EDUS] ` and go only to the configured recipient. CAPTCHA submission and final reservation always require current user confirmation.
