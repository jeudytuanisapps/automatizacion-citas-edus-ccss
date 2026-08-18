import unittest

from edus_monitor.model import slot_fingerprint


class SlotFingerprintTests(unittest.TestCase):
    def test_fingerprint_has_stable_canonical_value(self):
        self.assertEqual(
            slot_fingerprint(
                "21/08/2026",
                "06:30 A.M.",
                "Clínica Central",
                "Profesional A",
            ),
            "98866d09d27db10a0584d403e12e52d8bd6fe197bfaab31d184b1b0b9a18dc41",
        )

    def test_fingerprint_normalizes_unicode_whitespace_and_case(self):
        canonical = slot_fingerprint(
            "21/08/2026",
            "06:30 A.M.",
            "Clínica Central",
            "Profesional Á",
        )
        equivalent = slot_fingerprint(
            "  21/08/2026 ",
            "06:30\tA.M.",
            "CLÍNICA\u3000CENTRAL",
            "profesional á",
        )
        self.assertEqual(equivalent, canonical)

    def test_fingerprint_keeps_field_boundaries_unambiguous(self):
        self.assertNotEqual(
            slot_fingerprint("ab", "c", "", ""),
            slot_fingerprint("a", "bc", "", ""),
        )
