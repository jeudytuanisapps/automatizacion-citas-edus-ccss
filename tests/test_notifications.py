import unittest

from edus_monitor.model import Slot
from edus_monitor.notifications import (
    RECIPIENT,
    availability_email,
    error_email,
    reauth_email,
)


class NotificationTests(unittest.TestCase):
    def test_all_monitor_email_subjects_have_filter_prefix(self):
        messages = (
            availability_email([]),
            reauth_email(),
            error_email("sanitized failure"),
        )
        for message in messages:
            with self.subTest(subject=message.subject):
                self.assertTrue(message.subject.startswith("[CITA EDUS] "))

    def test_all_monitor_emails_have_the_fixed_recipient(self):
        messages = (
            availability_email([]),
            reauth_email(),
            error_email("sanitized failure"),
        )
        for message in messages:
            with self.subTest(subject=message.subject):
                self.assertEqual(message.recipient, "gilbertmg@gmail.com")
                self.assertEqual(message.recipient, RECIPIENT)

    def test_availability_email_contains_only_allowed_slot_fields(self):
        slot = Slot("21/08/2026", "06:30 A.M.", "Consultorio 2", "Profesional A", "hash")
        message = availability_email([slot])
        self.assertIn("Odontología", message.subject)
        self.assertIn("21/08/2026", message.body)
        self.assertIn("06:30 A.M.", message.body)
        self.assertIn("Consultorio 2", message.body)
        self.assertIn("Profesional A", message.body)
        self.assertNotIn("hash", message.body)

    def test_reauth_email_explains_total_pause_and_captcha_stop_boundary(self):
        message = reauth_email()
        body = message.body.lower()

        self.assertIn("tres", body)
        self.assertIn("pausado por completo", body)
        self.assertIn("resume-auth", body)
        self.assertIn("automático", body)
        self.assertIn("detectará", body)
        self.assertIn("detendrá esa pasada", body)
        self.assertIn("sin exponer ni enviar el reto", body)
        self.assertIn("no envíe su clave", body)
        self.assertNotIn("manual", body)
        self.assertNotIn("reconocimiento del captcha", body)
        self.assertNotIn("complete el captcha", body)

    def test_error_email_sanitizes_control_characters_and_length(self):
        message = error_email("fallo\ncon\tcontroles " + "x" * 500)
        self.assertNotIn("\n", message.subject + message.body)
        self.assertNotIn("\t", message.subject + message.body)
        self.assertNotIn("Detalle: ", message.body)

    def test_error_email_never_exposes_sensitive_diagnostic_detail(self):
        detail = "EDUS_CLAVE=secret; paciente 12345678; cita 21/08/2026; familiar 87654321\u2028"
        message = error_email(detail)
        self.assertNotIn("EDUS_CLAVE", message.subject + message.body)
        self.assertNotIn("secret", message.subject + message.body)
        self.assertNotIn("12345678", message.subject + message.body)
        self.assertNotIn("21/08/2026", message.subject + message.body)
        self.assertNotIn("87654321", message.subject + message.body)
        self.assertNotIn("\u2028", message.subject + message.body)
