import unittest
import traceback

from edus_monitor.browser import LoginOutcome
from edus_monitor.config import Credentials, OFFICIAL_URL
from edus_monitor.model import slot_fingerprint
from edus_monitor.playwright_browser import (
    PlaywrightBrowserFactory,
    TransientBrowserError,
    classify_exception,
    classify_login_page,
)


class FakeLocator:
    def __init__(self, page, name, *, count=1, visible=True):
        self.page = page
        self.name = name
        self._count = count
        self._visible = visible

    def count(self):
        return self._count

    def is_visible(self):
        return self._visible

    def fill(self, value):
        self.page.field_values[self.name] = value
        self.page.log.append(f"fill:{self.name}")

    def click(self):
        self.page.log.append(f"click:{self.name}")

    def select_option(self, value):
        self.page.log.append(f"select:{self.name}:{value}")

    def wait_for(self, *, state):
        self.page.log.append(f"wait:{self.name}:{state}")

    def all(self):
        return []

    def locator(self, selector):
        return FakeLocator(self.page, selector, count=0)


class FakeRowsLocator:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class FakeSlotRow:
    def __init__(self, values):
        self._values = values

    def locator(self, selector):
        if selector != "td":
            raise AssertionError(f"unexpected row selector: {selector}")
        return self

    def all_inner_texts(self):
        return self._values


class FakeAvailabilityTable(FakeLocator):
    def __init__(self, page, rows):
        super().__init__(page, "table:Disponibilidad")
        self._rows = [FakeSlotRow(row) for row in rows]

    def locator(self, selector):
        if selector != "tbody tr":
            raise AssertionError(f"unexpected table selector: {selector}")
        if self.page.availability_error is not None:
            raise self.page.availability_error
        return FakeRowsLocator(self._rows)


class FakePage:
    def __init__(
        self,
        *,
        captcha=False,
        rejection=False,
        authenticated=False,
        availability_rows=None,
        authenticate_after_wait=False,
        reject_after_waits=None,
        goto_error=None,
        availability_error=None,
    ):
        self.captcha = captcha
        self.rejection = rejection
        self.authenticated = authenticated
        self.field_values = {}
        self.log = []
        self.url = "/inicio" if authenticated else "/eduscitasweb/"
        self.availability_rows = availability_rows
        self.authenticate_after_wait = authenticate_after_wait
        self.reject_after_waits = reject_after_waits
        self.wait_count = 0
        self.goto_error = goto_error
        self.availability_error = availability_error

    def goto(self, url):
        self.log.append(f"goto:{url}")
        if self.goto_error is not None:
            raise self.goto_error

    def wait_for_timeout(self, milliseconds):
        self.log.append(f"wait:{milliseconds}")
        self.wait_count += 1
        if self.authenticate_after_wait:
            self.authenticated = True
            self.url = "/inicio"
        if self.reject_after_waits == self.wait_count:
            self.rejection = True

    def locator(self, selector):
        return FakeLocator(
            self,
            selector,
            count=1 if self.captcha and "captcha" in selector.casefold() else 0,
        )

    def get_by_text(self, text):
        has_text = (
            (self.captcha and text.casefold() == "captcha")
            or (self.rejection and "credencial" in text.casefold())
        )
        return FakeLocator(self, f"text:{text}", count=1 if has_text else 0)

    def get_by_label(self, label):
        return FakeLocator(self, f"label:{label}")

    def get_by_role(self, role, *, name):
        if role == "table" and name == "Disponibilidad" and self.availability_rows is not None:
            return FakeAvailabilityTable(self, self.availability_rows)
        return FakeLocator(self, f"{role}:{name}")


class FakeContext:
    def __init__(self, page, *, new_page_error=None):
        self.page = page
        self.closed = False
        self.new_page_error = new_page_error

    def new_page(self):
        if self.new_page_error is not None:
            raise self.new_page_error
        return self.page

    def close(self):
        self.closed = True


class FakeBrowser:
    def __init__(self, context, *, new_context_error=None):
        self.context = context
        self.closed = False
        self.new_context_error = new_context_error

    def new_context(self):
        if self.new_context_error is not None:
            raise self.new_context_error
        return self.context

    def close(self):
        self.closed = True


class FakeChromium:
    def __init__(self, browser, *, launch_error=None):
        self.browser = browser
        self.headless_values = []
        self.launch_error = launch_error

    def launch(self, *, headless):
        self.headless_values.append(headless)
        if self.launch_error is not None:
            raise self.launch_error
        return self.browser


class FakePlaywright:
    def __init__(self, chromium):
        self.chromium = chromium
        self.stopped = False

    def stop(self):
        self.stopped = True


class FakeLauncher:
    def __init__(self, playwright):
        self.playwright = playwright
        self.started = False

    def start(self):
        self.started = True
        return self.playwright


class LoginClassificationTests(unittest.TestCase):
    def test_captcha_marker_blocks_before_credentials_are_submitted(self):
        page = FakePage(captcha=True, rejection=False, authenticated=False)

        report = classify_login_page(page)

        self.assertEqual(report.outcome, LoginOutcome.CAPTCHA_BLOCKED)

    def test_explicit_rejection_is_distinct_from_transient_failure(self):
        self.assertEqual(
            classify_login_page(FakePage(rejection=True)).outcome,
            LoginOutcome.REJECTED,
        )
        self.assertEqual(
            classify_exception(TimeoutError()).outcome,
            LoginOutcome.TRANSIENT_ERROR,
        )

    def test_authenticated_route_is_distinct_from_unknown_page(self):
        self.assertEqual(
            classify_login_page(FakePage(authenticated=True)).outcome,
            LoginOutcome.AUTHENTICATED,
        )
        self.assertEqual(
            classify_login_page(FakePage()).outcome,
            LoginOutcome.TRANSIENT_ERROR,
        )


class PlaywrightAdapterTests(unittest.TestCase):
    def test_factory_defers_launcher_until_a_session_is_requested(self):
        launcher_calls = []
        page = FakePage()
        playwright = FakePlaywright(FakeChromium(FakeBrowser(FakeContext(page))))
        factory = PlaywrightBrowserFactory(
            OFFICIAL_URL,
            playwright_loader=lambda: (launcher_calls.append("loaded") or FakeLauncher(playwright)),
        )

        self.assertEqual(launcher_calls, [])
        self.assertTrue(callable(factory))

        session = factory()

        self.assertEqual(launcher_calls, ["loaded"])
        session.close()

    def test_session_closes_browser_resources_and_keeps_secrets_out_of_page_log(self):
        page = FakePage(authenticated=True)
        context = FakeContext(page)
        browser = FakeBrowser(context)
        playwright = FakePlaywright(FakeChromium(browser))
        launcher = FakeLauncher(playwright)
        secret = "not-a-real-password"
        factory = PlaywrightBrowserFactory(
            OFFICIAL_URL,
            headless=False,
            playwright_loader=lambda: launcher,
        )

        session = factory()
        report = session.login(Credentials("123456789", secret))
        session.close()

        self.assertEqual(report.outcome, LoginOutcome.AUTHENTICATED)
        self.assertEqual(page.field_values["label:Identificación"], "123456789")
        self.assertEqual(page.field_values["label:Clave"], secret)
        self.assertNotIn(secret, "\n".join(page.log))
        self.assertFalse(any("reserve" in event.casefold() for event in page.log))
        self.assertTrue(context.closed)
        self.assertTrue(browser.closed)
        self.assertTrue(playwright.stopped)
        self.assertEqual(playwright.chromium.headless_values, [False])
        self.assertEqual(page.log[0], f"goto:{OFFICIAL_URL}")

    def test_captcha_stops_login_before_any_field_is_filled(self):
        page = FakePage(captcha=True)
        launcher = FakeLauncher(FakePlaywright(FakeChromium(FakeBrowser(FakeContext(page)))))
        session = PlaywrightBrowserFactory(
            OFFICIAL_URL, playwright_loader=lambda: launcher
        )()

        report = session.login(Credentials("123456789", "not-a-real-password"))

        self.assertEqual(report.outcome, LoginOutcome.CAPTCHA_BLOCKED)
        self.assertEqual(page.field_values, {})
        self.assertFalse(any(event.startswith("click:") for event in page.log))

    def test_login_waits_for_a_sanitized_authenticated_route_after_submission(self):
        page = FakePage(authenticate_after_wait=True)
        launcher = FakeLauncher(FakePlaywright(FakeChromium(FakeBrowser(FakeContext(page)))))
        session = PlaywrightBrowserFactory(
            OFFICIAL_URL, playwright_loader=lambda: launcher
        )()

        report = session.login(Credentials("123456789", "not-a-real-password"))

        self.assertEqual(report.outcome, LoginOutcome.AUTHENTICATED)
        self.assertIn("click:button:Ingresar", page.log)
        self.assertIn("wait:100", page.log)

    def test_login_classifies_rejection_that_appears_at_wait_deadline(self):
        page = FakePage(reject_after_waits=50)
        launcher = FakeLauncher(FakePlaywright(FakeChromium(FakeBrowser(FakeContext(page)))))
        session = PlaywrightBrowserFactory(
            OFFICIAL_URL, playwright_loader=lambda: launcher
        )()

        report = session.login(Credentials("123456789", "not-a-real-password"))

        self.assertEqual(report.outcome, LoginOutcome.REJECTED)
        self.assertEqual(page.wait_count, 50)

    def test_factory_rejects_non_official_url(self):
        with self.assertRaises(ValueError):
            PlaywrightBrowserFactory("https://example.invalid/")

    def test_read_slots_selects_only_odontology_and_parses_four_visible_cells(self):
        page = FakePage(
            authenticated=True,
            availability_rows=[
                ["21/08/2026", "06:30", "Clínica Central", "Dra. Solís"],
            ],
        )
        launcher = FakeLauncher(FakePlaywright(FakeChromium(FakeBrowser(FakeContext(page)))))
        session = PlaywrightBrowserFactory(
            OFFICIAL_URL, playwright_loader=lambda: launcher
        )()

        slots = session.read_slots("27", "27055")

        self.assertEqual(len(slots), 1)
        self.assertEqual(slots[0].date, "21/08/2026")
        self.assertEqual(
            slots[0].fingerprint,
            slot_fingerprint("21/08/2026", "06:30", "Clínica Central", "Dra. Solís"),
        )
        self.assertIn("select:label:Servicio:27", page.log)
        self.assertIn("select:label:Especialidad:27055", page.log)
        self.assertIn("wait:table:Disponibilidad:visible", page.log)
        self.assertFalse(any("reserve" in event.casefold() for event in page.log))

    def test_read_slots_rejects_any_non_odontology_selection(self):
        page = FakePage(authenticated=True, availability_rows=[])
        launcher = FakeLauncher(FakePlaywright(FakeChromium(FakeBrowser(FakeContext(page)))))
        session = PlaywrightBrowserFactory(
            OFFICIAL_URL, playwright_loader=lambda: launcher
        )()

        with self.assertRaises(ValueError):
            session.read_slots("28", "27055")

        self.assertFalse(any(event.startswith("select:") for event in page.log))

    def test_read_slots_hides_dom_derived_error_chains(self):
        fixture_value = "PACIENTE-DE-PRUEBA"
        page = FakePage(
            authenticated=True,
            availability_rows=[],
            availability_error=ValueError(f"unexpected table value: {fixture_value}"),
        )
        launcher = FakeLauncher(FakePlaywright(FakeChromium(FakeBrowser(FakeContext(page)))))
        session = PlaywrightBrowserFactory(
            OFFICIAL_URL, playwright_loader=lambda: launcher
        )()

        with self.assertRaises(TransientBrowserError) as raised:
            session.read_slots("27", "27055")

        rendered = "".join(traceback.format_exception(raised.exception))
        self.assertIsNone(raised.exception.__cause__)
        self.assertTrue(raised.exception.__suppress_context__)
        self.assertNotIn(fixture_value, str(raised.exception))
        self.assertNotIn(fixture_value, rendered)

    def test_factory_stops_playwright_when_browser_launch_fails(self):
        playwright = FakePlaywright(
            FakeChromium(None, launch_error=RuntimeError("browser launch failed"))
        )
        launcher = FakeLauncher(playwright)
        factory = PlaywrightBrowserFactory(OFFICIAL_URL, playwright_loader=lambda: launcher)

        with self.assertRaises(RuntimeError):
            factory()

        self.assertTrue(playwright.stopped)

    def test_factory_closes_browser_when_context_creation_fails(self):
        browser = FakeBrowser(
            FakeContext(FakePage()), new_context_error=RuntimeError("context failed")
        )
        playwright = FakePlaywright(FakeChromium(browser))
        factory = PlaywrightBrowserFactory(
            OFFICIAL_URL, playwright_loader=lambda: FakeLauncher(playwright)
        )

        with self.assertRaises(RuntimeError):
            factory()

        self.assertTrue(browser.closed)
        self.assertTrue(playwright.stopped)

    def test_factory_closes_context_browser_and_runtime_when_navigation_fails(self):
        page = FakePage(goto_error=RuntimeError("navigation failed"))
        context = FakeContext(page)
        browser = FakeBrowser(context)
        playwright = FakePlaywright(FakeChromium(browser))
        factory = PlaywrightBrowserFactory(
            OFFICIAL_URL, playwright_loader=lambda: FakeLauncher(playwright)
        )

        with self.assertRaises(RuntimeError):
            factory()

        self.assertTrue(context.closed)
        self.assertTrue(browser.closed)
        self.assertTrue(playwright.stopped)

    def test_factory_closes_context_browser_and_runtime_when_page_creation_fails(self):
        context = FakeContext(FakePage(), new_page_error=RuntimeError("page creation failed"))
        browser = FakeBrowser(context)
        playwright = FakePlaywright(FakeChromium(browser))
        factory = PlaywrightBrowserFactory(
            OFFICIAL_URL, playwright_loader=lambda: FakeLauncher(playwright)
        )

        with self.assertRaises(RuntimeError):
            factory()

        self.assertTrue(context.closed)
        self.assertTrue(browser.closed)
        self.assertTrue(playwright.stopped)


if __name__ == "__main__":
    unittest.main()
