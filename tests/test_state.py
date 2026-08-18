import json
import tempfile
import unittest
from pathlib import Path

from edus_monitor.state import MonitorState, StateStore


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
        state = MonitorState(notified={"abc"}, auth_notice_sent=True, consecutive_errors=2)
        self.store.save(state)
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(set(payload), {"notified", "auth_notice_sent", "consecutive_errors"})

    def test_deduplicates_and_marks_fingerprints(self):
        state = MonitorState(notified={"old"})
        self.assertEqual(state.unseen(["old", "new"]), ["new"])
        state.mark_notified(["new"])
        self.assertEqual(state.unseen(["new"]), [])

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
