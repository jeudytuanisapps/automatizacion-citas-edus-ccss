import json
import hashlib
import tempfile
import unittest
from pathlib import Path

from edus_monitor.state import MonitorState, StateLock, StateStore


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
        state = MonitorState(
            notified={FINGERPRINT_ABC},
            auth_notice_sent=True,
            auth_failures=3,
            auth_paused=True,
            consecutive_errors=2,
        )
        self.store.save(state)
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(
            set(payload),
            {
                "notified",
                "auth_notice_sent",
                "auth_failures",
                "auth_paused",
                "consecutive_errors",
            },
        )

    def test_third_auth_failure_pauses_and_notifies_once(self):
        state = MonitorState()

        self.assertFalse(state.record_auth_failure())
        self.assertEqual(state.attempts_remaining, 2)
        self.assertFalse(state.record_auth_failure())
        self.assertEqual(state.attempts_remaining, 1)
        self.assertTrue(state.record_auth_failure())
        self.assertTrue(state.auth_paused)
        self.assertEqual(state.attempts_remaining, 0)
        self.assertFalse(state.auth_notice_sent)

        self.assertFalse(state.record_auth_failure())
        self.assertEqual(state.auth_failures, 3)

    def test_pause_notice_is_acknowledged_only_after_delivery(self):
        state = MonitorState(auth_failures=3, auth_paused=True)

        self.assertTrue(state.acknowledge_auth_notice())
        self.assertTrue(state.auth_notice_sent)
        self.assertFalse(state.acknowledge_auth_notice())

        closed = MonitorState()
        self.assertFalse(closed.acknowledge_auth_notice())
        self.assertFalse(closed.auth_notice_sent)

    def test_third_failure_notifies_even_when_legacy_notice_flag_is_set(self):
        state = MonitorState(auth_notice_sent=True)
        state.record_auth_failure()
        state.record_auth_failure()
        self.assertTrue(state.record_auth_failure())
        self.assertFalse(state.auth_notice_sent)

    def test_resume_and_success_reset_auth_circuit(self):
        state = MonitorState()
        for _ in range(3):
            state.record_auth_failure()

        state.resume_auth()

        self.assertFalse(state.auth_paused)
        self.assertEqual(state.auth_failures, 0)
        self.assertEqual(state.attempts_remaining, 3)
        self.assertFalse(state.auth_notice_sent)

    def test_success_resets_partial_auth_failures_while_circuit_is_closed(self):
        state = MonitorState()
        state.record_auth_failure()
        state.record_success()

        self.assertFalse(state.auth_paused)
        self.assertEqual(state.auth_failures, 0)
        self.assertEqual(state.attempts_remaining, 3)

    def test_auth_success_clears_partial_circuit_without_resetting_errors(self):
        state = MonitorState(
            auth_notice_sent=True,
            auth_failures=2,
            consecutive_errors=2,
        )

        state.record_auth_success()

        self.assertEqual(state.auth_failures, 0)
        self.assertFalse(state.auth_paused)
        self.assertFalse(state.auth_notice_sent)
        self.assertEqual(state.consecutive_errors, 2)

    def test_success_does_not_clear_paused_auth_circuit(self):
        state = MonitorState()
        for _ in range(3):
            state.record_auth_failure()
        state.acknowledge_auth_notice()

        state.record_success()

        self.assertTrue(state.auth_paused)
        self.assertEqual(state.auth_failures, 3)
        self.assertEqual(state.attempts_remaining, 0)
        self.assertTrue(state.auth_notice_sent)
        self.assertEqual(state.consecutive_errors, 0)

    def test_auth_circuit_round_trips_without_sensitive_state(self):
        state = MonitorState(
            notified={FINGERPRINT_ABC},
            auth_notice_sent=True,
            auth_failures=3,
            auth_paused=True,
            consecutive_errors=2,
        )
        self.store.save(state)

        self.assertEqual(self.store.load(), state)
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(
            set(payload),
            {
                "notified",
                "auth_notice_sent",
                "auth_failures",
                "auth_paused",
                "consecutive_errors",
            },
        )

    def test_old_state_defaults_to_closed_auth_circuit(self):
        self.path.write_text(
            json.dumps(
                {
                    "notified": [FINGERPRINT_ABC],
                    "auth_notice_sent": False,
                    "consecutive_errors": 1,
                }
            ),
            encoding="utf-8",
        )

        state = self.store.load()

        self.assertEqual(state.auth_failures, 0)
        self.assertFalse(state.auth_paused)

    def test_malformed_auth_circuit_recovers_to_empty_state(self):
        malformed = (
            {"auth_failures": -1, "auth_paused": False},
            {"auth_failures": 4, "auth_paused": True},
            {"auth_failures": True, "auth_paused": False},
            {"auth_failures": 3, "auth_paused": False},
            {"auth_failures": 2, "auth_paused": True},
        )
        for payload in malformed:
            with self.subTest(payload=payload):
                self.path.write_text(json.dumps(payload), encoding="utf-8")
                self.assertEqual(self.store.load(), MonitorState())

    def test_save_does_not_reuse_another_writers_temporary_path(self):
        shared_temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        shared_temporary.write_text("owned by another writer", encoding="utf-8")

        self.store.save(MonitorState(notified={FINGERPRINT_ABC}))

        self.assertEqual(
            shared_temporary.read_text(encoding="utf-8"),
            "owned by another writer",
        )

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


class StateLockTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.state_path = Path(self.temp_dir.name) / "state.json"
        self.now = 1_000.0
        self.lock = StateLock(
            self.state_path,
            clock=lambda: self.now,
            lease_seconds=1_800,
        )
        self.store = StateStore(self.state_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_expired_lease_is_reclaimed_after_owner_crash(self):
        abandoned_token = self.lock.acquire()

        self.now = 2_801.0
        replacement_token = self.lock.acquire()

        self.assertIsNotNone(replacement_token)
        self.assertNotEqual(replacement_token, abandoned_token)
        self.assertFalse(self.lock.release(abandoned_token))
        self.assertTrue(self.lock.release(replacement_token))

    def test_renew_extends_only_the_current_unexpired_lease(self):
        token = self.lock.acquire()
        self.now = 2_500.0

        self.assertFalse(self.lock.renew("wrong-token"))
        self.assertTrue(self.lock.renew(token))
        self.now = 4_000.0
        self.assertIsNone(self.lock.acquire())
        self.now = 4_301.0
        self.assertIsNotNone(self.lock.acquire())

    def test_lease_updates_do_not_reuse_a_shared_temporary_path(self):
        shared_temporary = self.lock.path.with_suffix(self.lock.path.suffix + ".tmp")
        shared_temporary.write_text("owned by another writer", encoding="utf-8")

        token = self.lock.acquire()
        self.assertTrue(self.lock.renew(token))

        self.assertEqual(
            shared_temporary.read_text(encoding="utf-8"),
            "owned by another writer",
        )

    def test_update_state_rejects_stale_token_without_writing(self):
        token = self.lock.acquire()
        replacement = StateLock(self.state_path, clock=lambda: self.now)
        self.now = 2_801.0
        replacement_token = replacement.acquire()
        self.assertIsNotNone(replacement_token)
        owned, result = self.lock.update_state(
            token,
            self.store,
            lambda state: state.record_error(),
        )
        self.assertFalse(owned)
        self.assertIsNone(result)
        self.assertEqual(self.store.load().consecutive_errors, 0)
