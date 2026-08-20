from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CaptchaObservation:
    """Privacy-safe indication that a page presents a CAPTCHA challenge."""

    present: bool
    kind: str = "unknown"


def _visible(locator) -> bool:
    if locator.count() == 0:
        return False
    is_visible = getattr(locator, "is_visible", None)
    return True if is_visible is None else bool(is_visible())


def detect_captcha(page) -> CaptchaObservation:
    """Detect a CAPTCHA from visible DOM markers without reading its contents."""
    image_selectors = ("[id*='captcha' i]", "[name*='captcha' i]")
    for selector in image_selectors:
        if _visible(page.locator(selector)):
            return CaptchaObservation(present=True, kind="image")
    if _visible(page.get_by_text("captcha")):
        return CaptchaObservation(present=True, kind="text")
    return CaptchaObservation(present=False)
