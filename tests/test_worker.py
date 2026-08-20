from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from edus_monitor.browser import LoginOutcome, LoginReport
from edus_monitor.config import Credentials, WorkerSettings
from edus_monitor.model import Slot, slot_fingerprint
from edus_monitor.state import MonitorState, StateLock, StateStore
from edus_monitor import worker
from edus_monitor.worker import WorkerResult, WorkerStatus, run_once


class FakeSession:
    def __init__(self, report, slots=None, on_read=None, read_error=None):
        self.report = report
        self.slots = [] if slots is None else slots
        self.on_read = on_read
        self.read_error = read_error
        self.login_calls = []
        self.read_calls = []
        self.close_calls = 0

    def login(self, credentials):
        self.login_calls.append(credentials)
        return self.report

    def read_slots(self, service_id, specialty_id):
        self.read_calls.append((service_id, specialty_id))
        if self.on_read is not None:
            self.on_read()
        if self.read_error is not None:
            raise self.read_error
        return self.slots

    def close(self):
        self.close_calls += 1


class FakeBrowserFactory:
    def __init__(self, sessions):
        self.sessions = list(sessions)
        self.calls = 0

    def __call__(self):
        self.calls += 1
        return self.sessions.pop(0)


class RecordingSender:
    def __init__(self):
        self.messages = []

    def send(self, email):
        self.messages.append(email)


class FailingSender(RecordingSender):
    def send(self, email):
        super().send(email)
        raise RuntimeError("mail transport unavailable")


class FailingAvailabilitySender(RecordingSender):
    def send(self, email):
        super().send(email)
        if "cupos" in email.subject.casefold():
            raise RuntimeError("availability mail transport unavailable")


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.state_path = Path(self.temp_dir.name) / "state.json"
        self.settings = WorkerSettings(
            state_path=self.state_path,
            credentials=Credentials("fixture-cedula", "fixture-clave"),
        )
        self.store = StateStore(self.state_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_main_runs_one_headless_pass_with_explicit_state(self):
        sender = RecordingSender()
        browser_factory = object()
        stdout = StringIO()
        with (
            patch.object(worker.WorkerSettings, "from_environment", return_value=self.settings),
            patch.object(worker, "_build_browser_factory", return_value=browser_factory),
            patch.object(
                worker,
                "run_once",
                return_value=WorkerResult(WorkerStatus.NO_SLOTS),
            ) as run_once_mock,
        ):
            exit_code = worker.main(
                ["--once", "--state", "C:/temp/edus.json", "--headless"],
                stdout,
                sender=sender,
            )

        expected_settings = WorkerSettings(
            state_path=Path("C:/temp/edus.json"),
            credentials=self.settings.credentials,
            headless=True,
        )
        self.assertEqual(exit_code, 0)
        run_once_mock.assert_called_once()
        called_settings, called_browser_factory = run_once_mock.call_args.args
        sender_factory = run_once_mock.call_args.kwargs["sender_factory"]
        self.assertEqual(called_settings, expected_settings)
        self.assertIs(called_browser_factory, browser_factory)
        self.assertIs(sender_factory(), sender)
        self.assertEqual(stdout.getvalue(), '{"status": "no_slots"}\n')

    def test_main_fails_closed_when_host_email_sender_is_unconfigured(self):
        stdout = StringIO()
        browser_factory = FakeBrowserFactory([])
        with (
            patch.object(worker.WorkerSettings, "from_environment", return_value=self.settings),
            patch.object(
                worker,
                "_host_email_sender",
                side_effect=ValueError("host sender is not configured"),
            ),
            patch.object(worker, "_build_browser_factory", return_value=browser_factory),
        ):
            exit_code = worker.main(
                ["--once", "--state", str(self.state_path)],
                stdout,
            )

        self.assertEqual(exit_code, 2)
        self.assertEqual(stdout.getvalue(), '{"status": "configuration_error"}\n')
        self.assertEqual(browser_factory.calls, 0)

    def test_main_resolves_host_email_sender_factory_from_environment(self):
        sender = RecordingSender()
        sender_factory = Mock(return_value=sender)
        browser_factory = FakeBrowserFactory(
            [FakeSession(LoginReport(LoginOutcome.AUTHENTICATED))]
        )
        stdout = StringIO()
        with (
            patch.dict(os.environ, {"EDUS_EMAIL_SENDER": "host_mail:create_sender"}),
            patch.object(worker.WorkerSettings, "from_environment", return_value=self.settings),
            patch.object(
                worker,
                "import_module",
                return_value=SimpleNamespace(create_sender=sender_factory),
            ) as import_module_mock,
            patch.object(worker, "_build_browser_factory", return_value=browser_factory),
        ):
            exit_code = worker.main(
                ["--once", "--state", str(self.settings.state_path)], stdout
            )

        self.assertEqual(exit_code, 0)
        import_module_mock.assert_called_once_with("host_mail")
        sender_factory.assert_called_once_with()
        self.assertEqual(browser_factory.calls, 1)
        self.assertEqual(stdout.getvalue(), '{"status": "no_slots"}\n')

    def test_main_returns_zero_for_recoverable_worker_statuses(self):
        sender = RecordingSender()
        with (
            patch.object(worker.WorkerSettings, "from_environment", return_value=self.settings),
            patch.object(worker, "_build_browser_factory", return_value=object()),
        ):
            for status in WorkerStatus:
                with self.subTest(status=status):
                    with patch.object(
                        worker,
                        "run_once",
                        return_value=WorkerResult(status),
                    ):
                        self.assertEqual(
                            worker.main(["--once"], StringIO(), sender=sender),
                            0,
                        )

    def test_main_does_not_resolve_host_sender_for_busy_run(self):
        self.assertIsNotNone(StateLock(self.state_path).acquire())
        resolver = Mock(side_effect=AssertionError("resolver must stay untouched"))
        browser_factory = FakeBrowserFactory([])
        stdout = StringIO()
        with (
            patch.object(worker.WorkerSettings, "from_environment", return_value=self.settings),
            patch.object(worker, "_host_email_sender", resolver),
            patch.object(worker, "_build_browser_factory", return_value=browser_factory),
        ):
            exit_code = worker.main(
                ["--once", "--state", str(self.state_path)],
                stdout,
            )

        self.assertEqual(exit_code, 0)
        self.assertEqual(stdout.getvalue(), '{"status": "busy"}\n')
        resolver.assert_not_called()
        self.assertEqual(browser_factory.calls, 0)

    def test_main_does_not_resolve_host_sender_for_sent_pause_wall(self):
        self.store.save(
            MonitorState(
                auth_failures=3,
                auth_paused=True,
                auth_notice_sent=True,
            )
        )
        resolver = Mock(side_effect=AssertionError("resolver must stay untouched"))
        browser_factory = FakeBrowserFactory([])
        stdout = StringIO()
        with (
            patch.object(worker.WorkerSettings, "from_environment", return_value=self.settings),
            patch.object(worker, "_host_email_sender", resolver),
            patch.object(worker, "_build_browser_factory", return_value=browser_factory),
        ):
            exit_code = worker.main(
                ["--once", "--state", str(self.state_path)],
                stdout,
            )

        self.assertEqual(exit_code, 0)
        self.assertEqual(stdout.getvalue(), '{"status": "paused"}\n')
        resolver.assert_not_called()
        self.assertEqual(browser_factory.calls, 0)

    def test_python_module_entry_point_returns_sanitized_configuration_status(self):
        environment = os.environ.copy()
        environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
        environment.pop("EDUS_CEDULA", None)
        environment.pop("EDUS_CLAVE", None)

        completed = subprocess.run(
            [sys.executable, "-m", "edus_monitor.worker", "--once"],
            capture_output=True,
            check=False,
            env=environment,
            text=True,
        )

        self.assertEqual(completed.returncode, 2)
        self.assertEqual(completed.stdout, '{"status": "configuration_error"}\n')
        self.assertEqual(completed.stderr, "")

    def test_operational_docs_use_24_hour_one_shot_captcha_boundary(self):
        root = Path(__file__).resolve().parents[1]
        runbook = (root / "EDUS-Monitor-Runbook.md").read_text(encoding="utf-8")
        guide = (root / "EDUS-Citas-Automation-Guide.md").read_text(encoding="utf-8")
        readme = (root / "README.md").read_text(encoding="utf-8")
        agents = (root / "AGENTS.md").read_text(encoding="utf-8")
        combined = "\n".join((runbook, guide, readme, agents)).casefold()

        self.assertIn("30 minutes", runbook)
        self.assertIn("24/7", runbook)
        self.assertIn("--once", runbook)
        self.assertIn("detect and stop this pass without exposing the challenge", combined)
        self.assertIn("recoverable transient failures return zero", combined)
        for retired_instruction in (
            "05:00",
            "08:00",
            "22:00",
            "captcha submission",
            "submit captcha",
            "solve captcha",
            "cada 5 minutos",
            "every 5m",
        ):
            self.assertNotIn(retired_instruction, combined)

    def test_busy_lease_exits_before_browser_creation(self):
        lock = StateLock(self.state_path)
        self.assertIsNotNone(lock.acquire())
        factory = FakeBrowserFactory([])
        sender = RecordingSender()

        result = run_once(self.settings, factory, sender)

        self.assertEqual(result.status, WorkerStatus.BUSY)
        self.assertEqual(factory.calls, 0)
        self.assertEqual(sender.messages, [])

    def test_paused_state_is_an_absolute_wall(self):
        self.store.save(MonitorState(auth_failures=3, auth_paused=True, auth_notice_sent=True))
        factory = FakeBrowserFactory([])
        sender = RecordingSender()

        result = run_once(self.settings, factory, sender)

        self.assertEqual(result.status, WorkerStatus.PAUSED)
        self.assertEqual(factory.calls, 0)
        self.assertEqual(sender.messages, [])

    def test_successful_login_queries_odontology_without_reservation(self):
        session = FakeSession(LoginReport(LoginOutcome.AUTHENTICATED))
        factory = FakeBrowserFactory([session])

        result = run_once(self.settings, factory, RecordingSender())

        self.assertEqual(result.status, WorkerStatus.NO_SLOTS)
        self.assertEqual(session.read_calls, [("27", "27055")])
        self.assertFalse(hasattr(session, "reserve"))
        self.assertEqual(session.close_calls, 1)

    def test_first_and_second_rejections_retry_with_fresh_sessions(self):
        first = FakeSession(LoginReport(LoginOutcome.REJECTED))
        second = FakeSession(LoginReport(LoginOutcome.REJECTED))
        third = FakeSession(LoginReport(LoginOutcome.AUTHENTICATED))
        factory = FakeBrowserFactory([first, second, third])

        result = run_once(self.settings, factory, RecordingSender())

        self.assertEqual(result.status, WorkerStatus.NO_SLOTS)
        self.assertEqual(factory.calls, 3)
        self.assertEqual([session.close_calls for session in (first, second, third)], [1, 1, 1])
        self.assertEqual(self.store.load().auth_failures, 0)

    def test_third_rejection_pauses_and_sends_one_sanitized_notice(self):
        sessions = [FakeSession(LoginReport(LoginOutcome.REJECTED)) for _ in range(3)]
        factory = FakeBrowserFactory(sessions)
        sender = RecordingSender()

        result = run_once(self.settings, factory, sender)

        self.assertEqual(result.status, WorkerStatus.AUTH_PAUSED)
        self.assertEqual(result.attempts_used, 3)
        self.assertTrue(result.notification_sent)
        state = self.store.load()
        self.assertTrue(state.auth_paused)
        self.assertTrue(state.auth_notice_sent)
        self.assertEqual(len(sender.messages), 1)
        self.assertEqual(sender.messages[0].recipient, "gilbertmg@gmail.com")
        content = sender.messages[0].subject + sender.messages[0].body
        for sensitive in (
            "fixture-cedula",
            "fixture-clave",
            "captcha-challenge-fixture",
            "patient-fixture",
        ):
            self.assertNotIn(sensitive, content)

        repeated = run_once(self.settings, FakeBrowserFactory([]), sender)

        self.assertEqual(repeated.status, WorkerStatus.PAUSED)
        self.assertEqual(len(sender.messages), 1)

    def test_failed_pause_notice_stays_pending_and_retries_without_browser(self):
        sessions = [FakeSession(LoginReport(LoginOutcome.REJECTED)) for _ in range(3)]
        first_sender = FailingSender()

        first = run_once(
            self.settings,
            FakeBrowserFactory(sessions),
            first_sender,
        )

        self.assertEqual(first.status, WorkerStatus.AUTH_PAUSED)
        self.assertFalse(first.notification_sent)
        state = self.store.load()
        self.assertTrue(state.auth_paused)
        self.assertFalse(state.auth_notice_sent)

        retry_factory = FakeBrowserFactory([])
        retry_sender = RecordingSender()
        retry = run_once(self.settings, retry_factory, retry_sender)

        self.assertEqual(retry.status, WorkerStatus.AUTH_PAUSED)
        self.assertTrue(retry.notification_sent)
        self.assertEqual(retry_factory.calls, 0)
        self.assertEqual(len(retry_sender.messages), 1)
        self.assertEqual(retry_sender.messages[0].recipient, "gilbertmg@gmail.com")
        self.assertTrue(self.store.load().auth_notice_sent)

    def test_lost_lease_before_pause_notice_keeps_notice_pending_for_retry(self):
        sessions = [FakeSession(LoginReport(LoginOutcome.REJECTED)) for _ in range(3)]
        first_sender = RecordingSender()

        with patch(
            "edus_monitor.worker.StateLock",
            side_effect=self._failing_renewal_factory(7),
        ):
            first = run_once(
                self.settings,
                FakeBrowserFactory(sessions),
                first_sender,
            )

        self.assertEqual(first.status, WorkerStatus.LEASE_LOST)
        self.assertEqual(first_sender.messages, [])
        self.assertTrue(self.store.load().auth_paused)
        self.assertFalse(self.store.load().auth_notice_sent)

        retry_factory = FakeBrowserFactory([])
        retry_sender = RecordingSender()
        retry = run_once(self.settings, retry_factory, retry_sender)

        self.assertEqual(retry.status, WorkerStatus.AUTH_PAUSED)
        self.assertEqual(retry_factory.calls, 0)
        self.assertEqual(len(retry_sender.messages), 1)
        self.assertTrue(self.store.load().auth_notice_sent)

    def test_lost_lease_after_pause_delivery_does_not_acknowledge_notice(self):
        sessions = [FakeSession(LoginReport(LoginOutcome.REJECTED)) for _ in range(3)]
        sender = RecordingSender()

        with patch(
            "edus_monitor.worker.StateLock",
            side_effect=self._failing_renewal_factory(8),
        ):
            result = run_once(
                self.settings,
                FakeBrowserFactory(sessions),
                sender,
            )

        self.assertEqual(result.status, WorkerStatus.LEASE_LOST)
        self.assertTrue(result.notification_sent)
        self.assertEqual(len(sender.messages), 1)
        self.assertFalse(self.store.load().auth_notice_sent)

    def test_captcha_blocks_without_consuming_auth_attempt(self):
        session = FakeSession(LoginReport(LoginOutcome.CAPTCHA_BLOCKED))

        result = run_once(self.settings, FakeBrowserFactory([session]), RecordingSender())

        self.assertEqual(result.status, WorkerStatus.CAPTCHA_BLOCKED)
        self.assertEqual(result.attempts_used, 0)
        self.assertEqual(self.store.load().auth_failures, 0)
        self.assertEqual(session.close_calls, 1)

    def test_transient_browser_failure_does_not_consume_auth_attempt(self):
        session = FakeSession(LoginReport(LoginOutcome.TRANSIENT_ERROR))

        result = run_once(self.settings, FakeBrowserFactory([session]), RecordingSender())

        self.assertEqual(result.status, WorkerStatus.TRANSIENT_ERROR)
        self.assertEqual(result.attempts_used, 0)
        state = self.store.load()
        self.assertEqual(state.auth_failures, 0)
        self.assertEqual(state.consecutive_errors, 1)

    def test_three_authenticated_read_failures_reach_generic_error_threshold(self):
        sender = RecordingSender()

        for _ in range(3):
            result = run_once(
                self.settings,
                FakeBrowserFactory(
                    [
                        FakeSession(
                            LoginReport(LoginOutcome.AUTHENTICATED),
                            read_error=RuntimeError("browser read failure"),
                        )
                    ]
                ),
                sender,
            )
            self.assertEqual(result.status, WorkerStatus.TRANSIENT_ERROR)

        self.assertEqual(self.store.load().consecutive_errors, 3)
        self.assertEqual(len(sender.messages), 1)
        self.assertIn("falló tres veces", sender.messages[0].subject)
        self.assertEqual(sender.messages[0].recipient, "gilbertmg@gmail.com")

    def test_three_availability_sender_failures_reach_generic_error_threshold(self):
        slot = self._slot()
        sender = FailingAvailabilitySender()

        for _ in range(3):
            result = run_once(
                self.settings,
                FakeBrowserFactory(
                    [FakeSession(LoginReport(LoginOutcome.AUTHENTICATED), [slot])]
                ),
                sender,
            )
            self.assertEqual(result.status, WorkerStatus.TRANSIENT_ERROR)

        self.assertEqual(self.store.load().consecutive_errors, 3)
        self.assertEqual(len(sender.messages), 4)
        self.assertEqual(
            sum("falló tres veces" in message.subject for message in sender.messages),
            1,
        )
        self.assertTrue(
            all(
                message.recipient == "gilbertmg@gmail.com"
                for message in sender.messages
            )
        )

    def test_successful_login_resets_partial_auth_failures_before_read_failure(self):
        self.store.save(MonitorState(auth_failures=2))
        read_failure = FakeSession(
            LoginReport(LoginOutcome.AUTHENTICATED),
            read_error=RuntimeError("browser read failure"),
        )

        first_result = run_once(
            self.settings,
            FakeBrowserFactory([read_failure]),
            RecordingSender(),
        )
        later_result = run_once(
            self.settings,
            FakeBrowserFactory(
                [
                    FakeSession(LoginReport(LoginOutcome.REJECTED)),
                    FakeSession(LoginReport(LoginOutcome.CAPTCHA_BLOCKED)),
                ]
            ),
            RecordingSender(),
        )

        self.assertEqual(first_result.status, WorkerStatus.TRANSIENT_ERROR)
        self.assertEqual(later_result.status, WorkerStatus.CAPTCHA_BLOCKED)
        state = self.store.load()
        self.assertEqual(state.auth_failures, 1)
        self.assertFalse(state.auth_paused)

    def test_lost_lease_before_transient_mutation_leaves_state_unchanged(self):
        with patch(
            "edus_monitor.worker.StateLock",
            side_effect=self._failing_renewal_factory(2),
        ):
            result = run_once(
                self.settings,
                FakeBrowserFactory([FakeSession(LoginReport(LoginOutcome.TRANSIENT_ERROR))]),
                RecordingSender(),
            )

        self.assertEqual(result.status, WorkerStatus.LEASE_LOST)
        self.assertEqual(self.store.load(), MonitorState())

    def test_lost_lease_before_rejection_mutation_does_not_consume_attempt(self):
        with patch(
            "edus_monitor.worker.StateLock",
            side_effect=self._failing_renewal_factory(2),
        ):
            result = run_once(
                self.settings,
                FakeBrowserFactory([FakeSession(LoginReport(LoginOutcome.REJECTED))]),
                RecordingSender(),
            )

        self.assertEqual(result.status, WorkerStatus.LEASE_LOST)
        self.assertEqual(self.store.load(), MonitorState())

    def test_lost_lease_before_no_slot_success_mutation_preserves_auth_failure(self):
        self.store.save(MonitorState(auth_failures=1))

        with patch(
            "edus_monitor.worker.StateLock",
            side_effect=self._failing_renewal_factory(4),
        ):
            result = run_once(
                self.settings,
                FakeBrowserFactory([FakeSession(LoginReport(LoginOutcome.AUTHENTICATED))]),
                RecordingSender(),
            )

        self.assertEqual(result.status, WorkerStatus.LEASE_LOST)
        self.assertEqual(self.store.load().auth_failures, 0)

    def test_failed_generic_error_email_is_not_reported_as_sent(self):
        self.store.save(MonitorState(consecutive_errors=2))
        sender = FailingSender()

        result = run_once(
            self.settings,
            FakeBrowserFactory([FakeSession(LoginReport(LoginOutcome.TRANSIENT_ERROR))]),
            sender,
        )

        self.assertEqual(result.status, WorkerStatus.TRANSIENT_ERROR)
        self.assertFalse(result.notification_sent)
        self.assertEqual(len(sender.messages), 1)

    def test_duplicate_slots_in_one_scan_are_emailed_once(self):
        slot = self._slot()
        sender = RecordingSender()

        result = run_once(
            self.settings,
            FakeBrowserFactory(
                [FakeSession(LoginReport(LoginOutcome.AUTHENTICATED), [slot, slot])]
            ),
            sender,
        )

        self.assertEqual(result.status, WorkerStatus.SLOTS_NOTIFIED)
        self.assertEqual(sender.messages[0].body.count(slot.date), 1)
        self.assertEqual(self.store.load().notified, {slot.fingerprint})

    def test_only_explicit_rejection_consumes_auth_attempt(self):
        class UnclassifiedReport:
            outcome = "unclassified"

        result = run_once(
            self.settings,
            FakeBrowserFactory([FakeSession(UnclassifiedReport())]),
            RecordingSender(),
        )

        self.assertEqual(result.status, WorkerStatus.TRANSIENT_ERROR)
        self.assertEqual(self.store.load().auth_failures, 0)

    def test_lost_lease_stops_before_next_state_or_email_mutation(self):
        now = [1_000.0]
        slot = self._slot()
        session = FakeSession(LoginReport(LoginOutcome.AUTHENTICATED), [slot], lambda: now.__setitem__(0, 2_801.0))
        sender = RecordingSender()

        with patch(
            "edus_monitor.worker.StateLock",
            side_effect=lambda path: StateLock(path, clock=lambda: now[0]),
        ):
            result = run_once(self.settings, FakeBrowserFactory([session]), sender)

        self.assertEqual(result.status, WorkerStatus.LEASE_LOST)
        self.assertEqual(sender.messages, [])
        self.assertEqual(self.store.load(), MonitorState())

    def test_unseen_synthetic_slot_is_emailed_and_marked_by_hash_only(self):
        slot = self._slot()
        sender = RecordingSender()

        result = run_once(
            self.settings,
            FakeBrowserFactory([FakeSession(LoginReport(LoginOutcome.AUTHENTICATED), [slot])]),
            sender,
        )

        self.assertEqual(result.status, WorkerStatus.SLOTS_NOTIFIED)
        self.assertEqual(result.slots_seen, 1)
        self.assertTrue(result.notification_sent)
        self.assertEqual(len(sender.messages), 1)
        state = self.store.load()
        self.assertEqual(state.notified, {slot.fingerprint})
        payload = self.state_path.read_text(encoding="utf-8")
        self.assertIn(slot.fingerprint, payload)
        for patient_value in (slot.date, slot.time, slot.clinic, slot.professional):
            self.assertNotIn(patient_value, payload)

    @staticmethod
    def _slot():
        date, time, clinic, professional = ("21/08/2026", "06:30", "Clínica de prueba", "Profesional de prueba")
        return Slot(date, time, clinic, professional, slot_fingerprint(date, time, clinic, professional))

    def _failing_renewal_factory(self, fail_on_call):
        renewal_calls = [0]

        def make_lock(path):
            lock = StateLock(path)
            renew = lock.renew

            def failing_renewal(token):
                renewal_calls[0] += 1
                if renewal_calls[0] == fail_on_call:
                    return False
                return renew(token)

            lock.renew = failing_renewal
            return lock

        return make_lock
