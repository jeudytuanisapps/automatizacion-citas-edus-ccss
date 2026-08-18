import unittest

from edus_monitor.model import Slot
from edus_monitor.notifications import availability_email, error_email, reauth_email


class NotificationTests(unittest.TestCase):
    def test_availability_email_contains_only_allowed_slot_fields(self):
        slot = Slot("21/08/2026", "06:30 A.M.", "Consultorio 2", "Profesional A", "hash")
        message = availability_email([slot])
        self.assertIn("Odontología", message.subject)
        self.assertIn("21/08/2026", message.body)
        self.assertIn("06:30 A.M.", message.body)
        self.assertIn("Consultorio 2", message.body)
        self.assertIn("Profesional A", message.body)
        self.assertNotIn("hash", message.body)

    def test_reauth_email_explains_manual_action(self):
        message = reauth_email()
        self.assertIn("iniciar sesión", message.body.lower())
        self.assertIn("CAPTCHA", message.body)

    def test_error_email_sanitizes_control_characters_and_length(self):
        message = error_email("fallo\ncon\tcontroles " + "x" * 500)
        self.assertNotIn("\n", message.body.split("Detalle: ", 1)[1])
        self.assertLessEqual(len(message.body.split("Detalle: ", 1)[1]), 240)
