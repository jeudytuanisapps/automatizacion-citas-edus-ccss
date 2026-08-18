import io
import json
import tempfile
import unittest
from pathlib import Path

from edus_monitor.cli import main


FINGERPRINT_A = "4a467007c104a335ebd2bbdddc44118621da9c5c3ebc3eb96a1bcf5ba16a519e"
FINGERPRINT_B = "d6fc94d450a3ff3dbaaae17386139be0cc7d6cf4fdd2cb429fe448745a75fcaa"


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.state = Path(self.temp_dir.name) / "state.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def call(self, *args):
        output = io.StringIO()
        code = main(["--state", str(self.state), *args], stdout=output)
        return code, json.loads(output.getvalue())

    def test_diff_and_mark_round_trip(self):
        _, first = self.call("diff", FINGERPRINT_A, FINGERPRINT_B)
        self.assertEqual(first, {"unseen": [FINGERPRINT_A, FINGERPRINT_B]})
        self.call("mark", FINGERPRINT_A)
        _, second = self.call("diff", FINGERPRINT_A, FINGERPRINT_B)
        self.assertEqual(second, {"unseen": [FINGERPRINT_B]})

    def test_diff_accepts_an_empty_slot_set(self):
        self.assertEqual(self.call("diff")[1], {"unseen": []})

    def test_lock_allows_only_one_owner_and_requires_matching_token(self):
        first = self.call("acquire")[1]
        self.assertTrue(first["acquired"])
        token = first["token"]

        self.assertEqual(self.call("acquire")[1], {"acquired": False})
        self.assertEqual(self.call("release", "wrong-token")[1], {"released": False})
        self.assertEqual(self.call("acquire")[1], {"acquired": False})
        self.assertEqual(self.call("release", token)[1], {"released": True})
        self.assertTrue(self.call("acquire")[1]["acquired"])

    def test_lock_renewal_reports_ownership(self):
        token = self.call("acquire")[1]["token"]

        self.assertEqual(self.call("renew", "wrong-token")[1], {"renewed": False})
        self.assertEqual(self.call("renew", token)[1], {"renewed": True})

    def test_auth_required_notifies_once(self):
        self.assertTrue(self.call("auth-required")[1]["notify"])
        self.assertFalse(self.call("auth-required")[1]["notify"])

    def test_third_error_notifies(self):
        self.assertFalse(self.call("error")[1]["notify"])
        self.assertFalse(self.call("error")[1]["notify"])
        self.assertTrue(self.call("error")[1]["notify"])
