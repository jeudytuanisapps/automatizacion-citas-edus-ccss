"""Read-only EDUS browser adapter with a lazy Playwright dependency."""

from __future__ import annotations

from typing import Callable, Protocol
from urllib.parse import urlparse

from .browser import LoginOutcome, LoginReport
from .captcha import detect_captcha
from .config import Credentials, OFFICIAL_URL
from .model import Slot, slot_fingerprint


SERVICE_ID = "27"
SPECIALTY_ID = "27055"
LOGIN_STATUS_WAIT_ATTEMPTS = 50
LOGIN_STATUS_WAIT_MILLISECONDS = 100


class TransientBrowserError(RuntimeError):
    """A browser operation failed without an authenticated EDUS outcome."""


class _PlaywrightLauncher(Protocol):
    def start(self): ...


def _is_visible(locator) -> bool:
    if locator.count() == 0:
        return False
    is_visible = getattr(locator, "is_visible", None)
    return True if is_visible is None else bool(is_visible())


def _has_visible_text(page, marker: str) -> bool:
    return _is_visible(page.get_by_text(marker))


def classify_exception(error: Exception) -> LoginReport:
    """Map browser and parsing failures to the privacy-safe transient state."""
    del error
    return LoginReport(LoginOutcome.TRANSIENT_ERROR)


def classify_login_page(page) -> LoginReport:
    """Classify only CAPTCHA, status text, and the route; never read page content."""
    try:
        captcha = detect_captcha(page)
        if captcha.present:
            return LoginReport(LoginOutcome.CAPTCHA_BLOCKED, captcha)
        if any(
            _has_visible_text(page, marker)
            for marker in ("credenciales", "incorrect", "rechazado")
        ):
            return LoginReport(LoginOutcome.REJECTED)
        route = urlparse(str(page.url)).path.casefold()
        if any(marker in route for marker in ("/inicio", "/menu", "/citas")):
            return LoginReport(LoginOutcome.AUTHENTICATED)
    except Exception as error:
        return classify_exception(error)
    return LoginReport(LoginOutcome.TRANSIENT_ERROR)


def wait_for_login_result(page) -> LoginReport:
    """Wait up to five seconds for a sanitized login outcome after submission."""
    for _ in range(LOGIN_STATUS_WAIT_ATTEMPTS):
        report = classify_login_page(page)
        if report.outcome is not LoginOutcome.TRANSIENT_ERROR:
            return report
        page.wait_for_timeout(LOGIN_STATUS_WAIT_MILLISECONDS)
    return LoginReport(LoginOutcome.TRANSIENT_ERROR)


class PlaywrightBrowserSession:
    """One browser context that can authenticate and read appointment availability."""

    def __init__(self, page, context, browser, playwright):
        self._page = page
        self._context = context
        self._browser = browser
        self._playwright = playwright
        self._closed = False

    def login(self, credentials: Credentials) -> LoginReport:
        try:
            captcha = detect_captcha(self._page)
            if captcha.present:
                return LoginReport(LoginOutcome.CAPTCHA_BLOCKED, captcha)
            self._page.get_by_label("Identificación").fill(credentials.cedula)
            self._page.get_by_label("Clave").fill(credentials.clave)
            self._page.get_by_role("button", name="Ingresar").click()
            return wait_for_login_result(self._page)
        except Exception as error:
            return classify_exception(error)

    def read_slots(self, service_id: str, specialty_id: str) -> list[Slot]:
        """Read the supported service's visible slots without selecting any slot."""
        if (service_id, specialty_id) != (SERVICE_ID, SPECIALTY_ID):
            raise ValueError("only service 27 and specialty 27055 may be read")
        try:
            self._page.get_by_label("Servicio").select_option(service_id)
            self._page.get_by_label("Especialidad").select_option(specialty_id)
            table = self._page.get_by_role("table", name="Disponibilidad")
            table.wait_for(state="visible")
            slots = []
            for row in table.locator("tbody tr").all():
                cells = row.locator("td").all_inner_texts()
                if len(cells) < 4:
                    raise ValueError("availability row does not contain four cells")
                date, time, clinic, professional = (cell.strip() for cell in cells[:4])
                slots.append(
                    Slot(
                        date=date,
                        time=time,
                        clinic=clinic,
                        professional=professional,
                        fingerprint=slot_fingerprint(date, time, clinic, professional),
                    )
                )
            return slots
        except Exception:
            raise TransientBrowserError("unable to read EDUS availability") from None

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._context.close()
        finally:
            try:
                self._browser.close()
            finally:
                self._playwright.stop()


class PlaywrightBrowserFactory:
    """Construct read-only sessions, importing Playwright only on first use."""

    def __init__(
        self,
        url: str,
        *,
        headless: bool = True,
        playwright_loader: Callable[[], _PlaywrightLauncher] | None = None,
    ):
        if url != OFFICIAL_URL:
            raise ValueError("only the official EDUS URL is permitted")
        self._url = url
        self._headless = headless
        self._playwright_loader = playwright_loader

    def __call__(self) -> PlaywrightBrowserSession:
        launcher = self._playwright_loader or _load_playwright_launcher
        playwright = None
        browser = None
        context = None
        try:
            playwright = launcher().start()
            browser = playwright.chromium.launch(headless=self._headless)
            context = browser.new_context()
            page = context.new_page()
            page.goto(self._url)
            return PlaywrightBrowserSession(page, context, browser, playwright)
        except Exception:
            _close_quietly(context, "close")
            _close_quietly(browser, "close")
            _close_quietly(playwright, "stop")
            raise


def _load_playwright_launcher() -> _PlaywrightLauncher:
    from playwright.sync_api import sync_playwright

    return sync_playwright()


def _close_quietly(resource, method: str) -> None:
    if resource is None:
        return
    try:
        getattr(resource, method)()
    except Exception:
        pass
