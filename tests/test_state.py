import json
import hashlib
import tempfile
import unittest
from pathlib import Path

from edus_monitor.state import MonitorState, StateStore


FINGERPRINT_OLD = hashlib.sha256(b"old").hexdigest()
FINGERPRINT_NEW = hashlib.sha256(b"new").hexdigest()
FINGERPRINT_ABC = hashlib.sha256(b"abc").hexdigest()


class StateStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.path = Path(self.temp_dir.name) / "state.json"
        self.store = StateStore(self.path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_missing_file_returns_empty_state(self):
        self.assertEqual(self.store.load(), MonitorState())

    def test_only_fingerprints_and_counters_are_persisted(self):
        state = MonitorState(notified={FINGERPRINT_ABC}, auth_notice_sent=True, consecutive_errors=2)
        self.store.save(state)
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(set(payload), {"notified", "auth_notice_sent", "consecutive_errors"})

    def test_deduplicates_and_marks_fingerprints(self):
        state = MonitorState(notified={FINGERPRINT_OLD})
        self.assertEqual(state.unseen([FINGERPRINT_OLD, FINGERPRINT_NEW]), [FINGERPRINT_NEW])
        state.mark_notified([FINGERPRINT_NEW])
        self.assertEqual(state.unseen([FINGERPRINT_NEW]), [])

    def test_rejects_non_sha256_fingerprints(self):
        with self.assertRaises(ValueError):
            MonitorState(notified={"123456789"})
        state = MonitorState()
        with self.assertRaises(ValueError):
            state.mark_notified(["not-a-fingerprint"])

    def test_save_rejects_post_construction_invalid_fingerprint(self):
        state = MonitorState()
        state.notified.add("patient-identifier")
        with self.assertRaises(ValueError):
            self.store.save(state)
        self.assertFalse(self.path.exists())

    def test_load_recovers_from_malformed_state(self):
        malformed_payloads = (
            "not json",
            json.dumps({"notified": "patient-id"}),
            json.dumps({"notified": [FINGERPRINT_ABC], "consecutive_errors": "two"}),
            json.dumps({"notified": [FINGERPRINT_ABC], "auth_notice_sent": "yes"}),
            json.dumps({"notified": ["patient-id"], "auth_notice_sent": False}),
        )
        for payload in malformed_payloads:
            with self.subTest(payload=payload):
                self.path.write_text(payload, encoding="utf-8")
                self.assertEqual(self.store.load(), MonitorState())

    def test_auth_notice_is_sent_once_until_success(self):
        state = MonitorState()
        self.assertTrue(state.mark_auth_required())
        self.assertFalse(state.mark_auth_required())
        state.record_success()
        self.assertTrue(state.mark_auth_required())

    def test_error_notice_fires_only_on_third_consecutive_error(self):
        state = MonitorState()
        self.assertFalse(state.record_error())
        self.assertFalse(state.record_error())
        self.assertTrue(state.record_error())
        self.assertFalse(state.record_error())
        state.record_success()
        self.assertEqual(state.consecutive_errors, 0)
