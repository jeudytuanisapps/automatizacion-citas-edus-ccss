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
        token = self.call("acquire")[1]["token"]
        self.call("mark", "--token", token, FINGERPRINT_A)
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

    def test_auth_required_reports_busy_owner_without_mutating(self):
        token = self.call("acquire")[1]["token"]
        self.assertEqual(self.call("auth-required")[1], {"updated": False})
        self.assertTrue(self.call("release", token)[1]["released"])

    def test_scheduled_mutators_require_tokens(self):
        for command, extra in (("mark", [FINGERPRINT_A]), ("success", []), ("error", [])):
            with self.subTest(command=command):
                code, response = self.call(command, *extra)
                self.assertEqual(code, 2)
                self.assertEqual(response, {"error": "lease token required"})

    def test_auth_failures_open_circuit_on_third_rejection(self):
        self.assertEqual(
            self.call("auth-status")[1],
            {"paused": False, "attempts_remaining": 3},
        )
        token = self.call("acquire")[1]["token"]
        self.assertEqual(
            self.call("auth-failed", "--token", token)[1],
            {"failures": 1, "attempts_remaining": 2, "paused": False, "notify": False},
        )
        self.call("auth-failed", "--token", token)
        self.assertEqual(
            self.call("auth-failed", "--token", token)[1],
            {"failures": 3, "attempts_remaining": 0, "paused": True, "notify": True},
        )
        self.assertEqual(
            self.call("auth-failed", "--token", token)[1],
            {"failures": 3, "attempts_remaining": 0, "paused": True, "notify": False},
        )

    def test_resume_auth_waits_for_active_scheduled_owner(self):
        token = self.call("acquire")[1]["token"]
        for _ in range(3):
            self.call("auth-failed", "--token", token)

        self.assertEqual(self.call("resume-auth")[1], {"resumed": False})
        self.assertTrue(self.call("auth-status")[1]["paused"])

        self.assertEqual(self.call("release", token)[1], {"released": True})
        self.assertEqual(self.call("resume-auth")[1], {"resumed": True})
        self.assertEqual(
            self.call("auth-status")[1],
            {"paused": False, "attempts_remaining": 3},
        )

    def test_success_does_not_clear_paused_auth_circuit(self):
        token = self.call("acquire")[1]["token"]
        for _ in range(3):
            self.call("auth-failed", "--token", token)

        self.assertEqual(self.call("success", "--token", token)[1], {"ok": True})
        self.assertEqual(
            self.call("auth-status")[1],
            {"paused": True, "attempts_remaining": 0},
        )

    def test_third_error_notifies(self):
        token = self.call("acquire")[1]["token"]
        self.assertFalse(self.call("error", "--token", token)[1]["notify"])
        self.assertFalse(self.call("error", "--token", token)[1]["notify"])
        self.assertTrue(self.call("error", "--token", token)[1]["notify"])

    def test_auth_failed_requires_current_lease_token(self):
        code, response = self.call("auth-failed")
        self.assertNotEqual(code, 0)
        self.assertIn("token", response["error"])

    def test_stale_token_does_not_mutate_state(self):
        stale = self.call("acquire")[1]["token"]
        self.assertTrue(self.call("release", stale)[1]["released"])
        current = self.call("acquire")[1]["token"]

        self.assertEqual(
            self.call("mark", "--token", stale, FINGERPRINT_A)[1],
            {"updated": False},
        )
        self.assertEqual(
            self.call("diff", FINGERPRINT_A)[1],
            {"unseen": [FINGERPRINT_A]},
        )
        self.call("release", current)
