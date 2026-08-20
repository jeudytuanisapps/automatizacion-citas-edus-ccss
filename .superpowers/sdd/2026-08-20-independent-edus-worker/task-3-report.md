# Task 3 report: Define the browser and CAPTCHA safety seams

## Implementation

- Added immutable `CaptchaObservation` and `detect_captcha(page)`, limited to CAPTCHA-related DOM selectors and visible text markers.
- Added `LoginOutcome`, immutable `LoginReport`, `BrowserSession`, and `BrowserFactory` interfaces.
- The browser protocol exposes only login, read-only slot discovery, and close; it has no reservation operation.
- Added fake-page and fake-session unit tests without Playwright or live EDUS access.

## Validation

- Red phase: focused tests failed with the expected `ModuleNotFoundError` for the new modules.
- Focused phase: `python -m unittest tests.test_captcha tests.test_browser -v` — 5 tests passed.
- Full suite: `python -m unittest discover -s tests -v` — 54 tests passed.
- `git diff --check` — clean.

## Concerns

- The detector intentionally reports only coarse kind (`image`, `text`, or `unknown`) and never exposes challenge text, OCR output, screenshots, cookies, or answers.
