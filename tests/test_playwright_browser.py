import unittest

from edus_monitor.browser import LoginOutcome
from edus_monitor.config import Credentials, OFFICIAL_URL
from edus_monitor.model import slot_fingerprint
from edus_monitor.playwright_browser import (
    PlaywrightBrowserFactory,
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
        return FakeRowsLocator(self._rows)


class FakePage:
    def __init__(
        self, *, captcha=False, rejection=False, authenticated=False, availability_rows=None
    ):
        self.captcha = captcha
        self.rejection = rejection
        self.authenticated = authenticated
        self.field_values = {}
        self.log = []
        self.url = "/inicio" if authenticated else "/eduscitasweb/"
        self.availability_rows = availability_rows

    def goto(self, url):
        self.log.append(f"goto:{url}")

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
    def __init__(self, page):
        self.page = page
        self.closed = False

    def new_page(self):
        return self.page

    def close(self):
        self.closed = True


class FakeBrowser:
    def __init__(self, context):
        self.context = context
        self.closed = False

    def new_context(self):
        return self.context

    def close(self):
        self.closed = True


class FakeChromium:
    def __init__(self, browser):
        self.browser = browser
        self.headless_values = []

    def launch(self, *, headless):
        self.headless_values.append(headless)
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
        factory = PlaywrightBrowserFactory(
            OFFICIAL_URL,
            playwright_loader=lambda: launcher_calls.append("loaded"),
        )

        self.assertEqual(launcher_calls, [])
        self.assertTrue(callable(factory))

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


if __name__ == "__main__":
    unittest.main()
