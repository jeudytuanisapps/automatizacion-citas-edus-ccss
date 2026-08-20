from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CaptchaObservation:
    """Privacy-safe indication that a page presents a CAPTCHA challenge."""

    present: bool
    kind: str = "unknown"


def detect_captcha(page) -> CaptchaObservation:
    """Detect a CAPTCHA from visible DOM markers without reading its contents."""
    image_selectors = ("[id*='captcha' i]", "[name*='captcha' i]")
    for selector in image_selectors:
        if page.locator(selector).count() > 0:
            return CaptchaObservation(present=True, kind="image")
    if page.get_by_text("captcha").count() > 0:
        return CaptchaObservation(present=True, kind="text")
    return CaptchaObservation(present=False)
