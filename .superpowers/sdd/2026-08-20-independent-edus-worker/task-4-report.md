# Task 4 report: Implement the lazy, read-only Playwright EDUS adapter

## Implementation

- Added `PlaywrightBrowserFactory`, which accepts only `OFFICIAL_URL`, imports `playwright.sync_api` only when a session is requested, launches Chromium with the configured headless setting, opens that URL, and returns a `PlaywrightBrowserSession`.
- Added `PlaywrightBrowserSession.login()` with a CAPTCHA check before either credential field is filled. It uses only label/role locators, reports CAPTCHA and explicit rejection separately, and maps timeout, browser, and parsing failures to `TRANSIENT_ERROR` without exposing diagnostics.
- Added `read_slots()` as a strictly read-only path: it accepts only service `27` and specialty `27055`, selects those values, waits for the visible availability table, reads the first four cells of each row, and produces in-memory SHA-256 slot fingerprints.
- Added idempotent resource cleanup. `close()` closes the context, browser, and Playwright runtime even when an earlier close step fails.
- The adapter has no screenshot, page-content logging, CAPTCHA-solving, reservation, hold, or booking operation.

## Test-first evidence

- Initial adapter suite: failed as expected with `ModuleNotFoundError: edus_monitor.playwright_browser` before production code existed.
- Login/lifecycle green phase: 7 focused tests passed.
- Read-only slot-discovery red phase: the two new tests failed as expected with `AttributeError` because `read_slots` did not yet exist.
- Final focused suite: `python -m unittest tests.test_playwright_browser -v` — 9 tests passed.
- Full suite: `python -m unittest discover -s tests -v` — 64 tests passed.
- `git diff --check` — clean before staging; the staged check is run immediately before commit.

## Self-review

- Verified the production module has no top-level Playwright import.
- Verified navigation is fixed to the official EDUS URL and any other URL is rejected.
- Verified fake browser logs never include the credential value, CAPTCHA stops before field fills/clicks, and no fake reservation call appears.
- Verified only the supported service/specialty pair is selectable and only four visible slot fields become `Slot` values.

## Concerns

- The DOM labels, rejection text markers, authenticated route markers, and availability-table accessible name are intentionally conservative assumptions from the implementation brief. They should be checked against an authorized, manually observed EDUS session before enabling the scheduled worker; that validation must not reserve an appointment.
- `read_slots()` surfaces browser/table/parsing failures as `TransientBrowserError`; the Task 5 worker must treat that exception as a transient pass failure without changing authentication counters.

## Round 1 review fixes

- Added a bounded five-second post-submission wait that repeatedly classifies only the coarse CAPTCHA, rejection-text, and route markers. This prevents a page that is still transitioning after `Ingresar` from being reported as a transient failure prematurely; a wait failure or exhausted wait remains `TRANSIENT_ERROR`.
- Suppressed the exception chain on read-only browser and parsing failures with `raise ... from None`. The public `TransientBrowserError` message is fixed and a regression test verifies that neither its string nor formatted traceback contains a DOM-derived fixture value.
- Added cleanup-on-factory-failure for each partially constructed resource. Browser launch failure stops Playwright; context failure closes the browser and stops Playwright; page creation and navigation failures close context, browser, and runtime.
- Strengthened lazy-loading coverage to prove the injected launcher is not called at factory construction and is called only when the first session is requested.

## Round 1 validation

- Red phase: 5 new focused regression tests failed against the reviewed implementation for the expected missing wait, exception chain, and cleanup behavior.
- Focused suite: `python -m unittest tests.test_playwright_browser -v` — 15 tests passed.
- Full suite: `python -m unittest discover -s tests -v` — 70 tests passed.
- `git diff --check` — clean.

## Round 2 review fix

- Added a final sanitized classification immediately after the fiftieth 100 ms wait. A rejection or authenticated route that becomes visible exactly at the five-second deadline is now returned as its actual outcome rather than `TRANSIENT_ERROR`.
- Added a deadline regression using a fake page that exposes the explicit rejection marker only after the fiftieth wait.

## Round 2 validation

- Red phase: the deadline regression failed with `TRANSIENT_ERROR` before the final check was added.
- Focused suite: `python -m unittest tests.test_playwright_browser -v` — 16 tests passed.
- Full suite: `python -m unittest discover -s tests -v` — 71 tests passed.
- `git diff --check` — clean.
