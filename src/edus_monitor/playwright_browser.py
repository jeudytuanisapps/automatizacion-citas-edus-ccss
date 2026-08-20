"""Read-only EDUS browser adapter with a lazy Playwright dependency."""

from __future__ import annotations

import unicodedata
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
LOGIN_ERROR_SELECTORS = (
    '[role="alert"]:visible',
    ".ui-messages-error-summary:visible",
    ".ui-message-error-detail:visible",
)
LOGIN_REJECTION_PHRASES = frozenset(
    {
        "credenciales incorrectas",
        "identificación o clave incorrecta",
        "los datos de ingreso no son correctos",
        "usuario o contraseña incorrectos",
    }
)
EMPTY_AVAILABILITY_PHRASES = frozenset(
    {
        "no hay cupos disponibles",
        "no se encontraron cupos disponibles",
    }
)
AJAX_IDLE_EXPRESSION = """() => {
    const queue = globalThis.PrimeFaces?.ajax?.Queue;
    return !queue || queue.isEmpty();
}"""


class TransientBrowserError(RuntimeError):
    """A browser operation failed without an authenticated EDUS outcome."""


class _PlaywrightLauncher(Protocol):
    def start(self): ...


def _normalized_phrase(value: str) -> str:
    return " ".join(str(value).split()).casefold().rstrip(".")


def _is_official_origin(value: object) -> bool:
    try:
        route = urlparse(str(value))
        port = route.port
    except (TypeError, ValueError):
        return False
    return bool(
        route.scheme.casefold() == "https"
        and route.hostname is not None
        and route.hostname.casefold() == "edus.ccss.sa.cr"
        and port in (None, 443)
    )


def _has_scoped_login_rejection(page) -> bool:
    for selector in LOGIN_ERROR_SELECTORS:
        locator = page.locator(selector)
        if locator.count() == 0:
            continue
        for text in locator.all_inner_texts():
            if _normalized_phrase(text) in LOGIN_REJECTION_PHRASES:
                return True
    return False


def _normalized_header(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", str(value))
    unaccented = "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character)
    )
    return " ".join(unaccented.split()).casefold()


def _availability_columns(headers: list[str]) -> dict[str, int]:
    aliases = {
        "fecha": "date",
        "hora": "time",
        "consultorio": "clinic",
        "funcionario": "professional",
        "profesional": "professional",
    }
    columns = {}
    for index, header in enumerate(headers):
        field = aliases.get(_normalized_header(header))
        if field is None:
            continue
        if field in columns:
            raise ValueError("availability table contains duplicate slot headers")
        columns[field] = index
    if set(columns) != {"date", "time", "clinic", "professional"}:
        raise ValueError("availability table is missing required slot headers")
    return columns


def _is_empty_availability_row(cells: list[str]) -> bool:
    return len(cells) == 1 and _normalized_phrase(cells[0]) in EMPTY_AVAILABILITY_PHRASES


def classify_exception(error: Exception) -> LoginReport:
    """Map browser and parsing failures to the privacy-safe transient state."""
    del error
    return LoginReport(LoginOutcome.TRANSIENT_ERROR)


def classify_login_page(page) -> LoginReport:
    """Classify only CAPTCHA, status text, and the route; never read page content."""
    try:
        if not _is_official_origin(page.url):
            return LoginReport(LoginOutcome.TRANSIENT_ERROR)
        captcha = detect_captcha(page)
        if captcha.present:
            return LoginReport(LoginOutcome.CAPTCHA_BLOCKED, captcha)
        if _has_scoped_login_rejection(page):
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
    return classify_login_page(page)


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
            if not _is_official_origin(self._page.url):
                return LoginReport(LoginOutcome.TRANSIENT_ERROR)
            captcha = detect_captcha(self._page)
            if captcha.present:
                return LoginReport(LoginOutcome.CAPTCHA_BLOCKED, captcha)
            if not _is_official_origin(self._page.url):
                return LoginReport(LoginOutcome.TRANSIENT_ERROR)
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
            service = self._page.get_by_label("Servicio")
            specialty = self._page.get_by_label("Especialidad")
            service.select_option(service_id)
            specialty.locator(
                f'option[value="{specialty_id}"]'
            ).wait_for(state="attached")
            specialty.select_option(specialty_id)
            self._page.wait_for_function(AJAX_IDLE_EXPRESSION)
            table = self._page.get_by_role("table", name="Disponibilidad")
            table.wait_for(state="visible")
            table.locator("tbody").wait_for(state="attached")
            columns = _availability_columns(
                table.locator("thead th").all_inner_texts()
            )
            slots = []
            for row in table.locator("tbody tr").all():
                cells = row.locator("td").all_inner_texts()
                if _is_empty_availability_row(cells):
                    continue
                if len(cells) <= max(columns.values()):
                    raise ValueError("availability row is missing required slot cells")
                date = cells[columns["date"]].strip()
                time = cells[columns["time"]].strip()
                clinic = cells[columns["clinic"]].strip()
                professional = cells[columns["professional"]].strip()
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
            if not _is_official_origin(page.url):
                raise TransientBrowserError("official EDUS navigation was not retained")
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
