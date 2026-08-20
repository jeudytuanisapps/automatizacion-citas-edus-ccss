import unittest

from edus_monitor.browser import BrowserSession, LoginOutcome, LoginReport
from edus_monitor.model import Slot


class _FakeSession:
    def login(self, credentials):
        return LoginReport(LoginOutcome.AUTHENTICATED)

    def read_slots(self, service_id, specialty_id):
        return [Slot("21/08/2026", "06:30", "Clinica", "Profesional", "a" * 64)]

    def close(self):
        return None


class BrowserProtocolTests(unittest.TestCase):
    def test_session_exposes_login_and_read_slots_but_no_reservation(self):
        session = _FakeSession()
        self.assertIsInstance(session.login(None), LoginReport)
        self.assertEqual(len(session.read_slots("27", "27055")), 1)
        self.assertFalse(hasattr(BrowserSession, "reserve"))

    def test_login_outcomes_are_explicit(self):
        self.assertEqual({outcome.value for outcome in LoginOutcome}, {
            "authenticated", "rejected", "captcha_blocked", "transient_error"
        })


if __name__ == "__main__":
    unittest.main()
