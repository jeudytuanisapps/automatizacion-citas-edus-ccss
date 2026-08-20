from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, replace
from enum import Enum
from importlib import import_module
from pathlib import Path
from typing import Callable, Mapping, Protocol

from .browser import BrowserFactory, BrowserSession, LoginOutcome
from .config import ConfigurationError, WorkerSettings
from .model import Slot, slot_fingerprint
from .notifications import Email, availability_email, error_email, reauth_email
from .state import StateLock, StateStore


class EmailSender(Protocol):
    """Host-provided transport for already-rendered, privacy-safe emails."""

    def send(self, email: Email) -> None: ...


EmailSenderFactory = Callable[[], EmailSender]


class WorkerStatus(str, Enum):
    BUSY = "busy"
    PAUSED = "paused"
    AUTHENTICATED = "authenticated"
    AUTH_PAUSED = "auth_paused"
    CAPTCHA_BLOCKED = "captcha_blocked"
    NO_SLOTS = "no_slots"
    SLOTS_NOTIFIED = "slots_notified"
    TRANSIENT_ERROR = "transient_error"
    LEASE_LOST = "lease_lost"


@dataclass(frozen=True, slots=True)
class WorkerResult:
    status: WorkerStatus
    attempts_used: int = 0
    slots_seen: int = 0
    notification_sent: bool = False


def parser() -> argparse.ArgumentParser:
    """Build the one-shot worker command parser."""
    result = argparse.ArgumentParser()
    result.add_argument("--once", action="store_true", required=True)
    result.add_argument(
        "--state",
        type=Path,
        default=Path(os.environ.get("EDUS_MONITOR_STATE", ".edus-monitor-state.json")),
    )
    display = result.add_mutually_exclusive_group()
    display.add_argument("--headless", action="store_const", const=True, dest="headless")
    display.add_argument("--headed", action="store_const", const=False, dest="headless")
    result.set_defaults(headless=None)
    return result


def _host_email_sender(environ: Mapping[str, str] | None = None) -> EmailSender:
    """Resolve a host-owned sender factory without handling mail credentials."""
    values = os.environ if environ is None else environ
    configured_factory = values.get("EDUS_EMAIL_SENDER", "").strip()
    module_name, separator, factory_name = configured_factory.partition(":")
    if not separator or not _valid_factory_path(module_name, factory_name):
        raise ConfigurationError("a valid host EmailSender factory is required")
    try:
        factory = getattr(import_module(module_name), factory_name)
        sender = factory()
        send = getattr(sender, "send")
    except Exception:
        raise ConfigurationError("host EmailSender integration is unavailable") from None
    if not callable(factory) or not callable(send):
        raise ConfigurationError("host EmailSender integration is invalid")
    return sender


def _valid_factory_path(module_name: str, factory_name: str) -> bool:
    return bool(
        module_name
        and factory_name
        and all(
            part.isidentifier() and not part.startswith("_")
            for part in module_name.split(".")
        )
        and factory_name.isidentifier()
        and not factory_name.startswith("_")
    )


def _build_browser_factory(settings: WorkerSettings) -> BrowserFactory:
    """Import the optional browser adapter only for an actual worker pass."""
    from .playwright_browser import PlaywrightBrowserFactory

    return PlaywrightBrowserFactory(settings.official_url, headless=settings.headless)


def _write_status(stdout, status: str) -> None:
    stdout.write(json.dumps({"status": status}) + "\n")


def main(argv=None, stdout=None, *, sender: EmailSender | None = None) -> int:
    """Run exactly one privacy-safe availability pass and emit sanitized JSON."""
    args = parser().parse_args(argv)
    stdout = stdout or sys.stdout
    try:
        settings = WorkerSettings.from_environment()
        settings = replace(settings, state_path=args.state)
        if args.headless is not None:
            settings = replace(settings, headless=args.headless)
        browser_factory = _build_browser_factory(settings)
    except (ConfigurationError, ValueError):
        _write_status(stdout, "configuration_error")
        return 2

    sender_factory = (lambda: sender) if sender is not None else _host_email_sender
    try:
        result = run_once(
            settings,
            browser_factory,
            sender_factory=sender_factory,
        )
    except (ConfigurationError, ValueError):
        _write_status(stdout, "configuration_error")
        return 2
    except Exception:
        _write_status(stdout, "worker_error")
        return 1

    _write_status(stdout, result.status.value)
    return 0


def _record_transient_error(
    lock: StateLock,
    token: str,
    store: StateStore,
    sender: EmailSender,
    *,
    attempts_used: int,
) -> WorkerResult:
    if not lock.renew(token):
        return WorkerResult(WorkerStatus.LEASE_LOST, attempts_used=attempts_used)
    owned, notify = lock.update_state(token, store, lambda state: state.record_error())
    if not owned:
        return WorkerResult(WorkerStatus.LEASE_LOST, attempts_used=attempts_used)
    if not notify:
        return WorkerResult(WorkerStatus.TRANSIENT_ERROR, attempts_used=attempts_used)
    if not lock.renew(token):
        return WorkerResult(WorkerStatus.LEASE_LOST, attempts_used=attempts_used)
    try:
        sender.send(error_email("transient browser failure"))
    except Exception:
        return WorkerResult(WorkerStatus.TRANSIENT_ERROR, attempts_used=attempts_used)
    return WorkerResult(
        WorkerStatus.TRANSIENT_ERROR,
        attempts_used=attempts_used,
        notification_sent=True,
    )


def _deliver_pending_auth_notice(
    lock: StateLock,
    token: str,
    store: StateStore,
    sender: EmailSender,
    *,
    attempts_used: int,
) -> WorkerResult:
    if not lock.renew(token):
        return WorkerResult(WorkerStatus.LEASE_LOST, attempts_used=attempts_used)
    try:
        sender.send(reauth_email())
    except Exception:
        return WorkerResult(WorkerStatus.AUTH_PAUSED, attempts_used=attempts_used)
    if not lock.renew(token):
        return WorkerResult(
            WorkerStatus.LEASE_LOST,
            attempts_used=attempts_used,
            notification_sent=True,
        )
    owned, _ = lock.update_state(
        token,
        store,
        lambda state: state.acknowledge_auth_notice(),
    )
    if not owned:
        return WorkerResult(
            WorkerStatus.LEASE_LOST,
            attempts_used=attempts_used,
            notification_sent=True,
        )
    return WorkerResult(
        WorkerStatus.AUTH_PAUSED,
        attempts_used=attempts_used,
        notification_sent=True,
    )


def _fingerprinted_slots(slots: list[Slot]) -> list[Slot]:
    """Recompute fingerprints rather than trusting data returned by an adapter."""
    return [
        Slot(
            date=slot.date,
            time=slot.time,
            clinic=slot.clinic,
            professional=slot.professional,
            fingerprint=slot_fingerprint(
                slot.date,
                slot.time,
                slot.clinic,
                slot.professional,
            ),
        )
        for slot in slots
    ]


def run_once(
    settings: WorkerSettings,
    browser_factory: BrowserFactory,
    sender: EmailSender | None = None,
    *,
    sender_factory: EmailSenderFactory | None = None,
) -> WorkerResult:
    """Perform one read-only, lease-protected EDUS availability pass."""
    if sender is not None and sender_factory is not None:
        raise ValueError("provide an EmailSender or EmailSender factory, not both")
    store = StateStore(settings.state_path)
    lock = StateLock(settings.state_path)
    token = lock.acquire()
    if token is None:
        return WorkerResult(WorkerStatus.BUSY)

    attempts_used = 0
    authenticated_session: BrowserSession | None = None
    try:
        state = store.load()
        if state.auth_paused:
            if state.auth_notice_sent:
                return WorkerResult(WorkerStatus.PAUSED)
            active_sender = _resolve_sender(sender, sender_factory)
            return _deliver_pending_auth_notice(
                lock,
                token,
                store,
                active_sender,
                attempts_used=attempts_used,
            )

        active_sender = _resolve_sender(sender, sender_factory)

        for _ in range(state.attempts_remaining):
            if not lock.renew(token):
                return WorkerResult(WorkerStatus.LEASE_LOST, attempts_used=attempts_used)
            session: BrowserSession | None = None
            try:
                session = browser_factory()
                report = session.login(settings.credentials)
            except Exception:
                if session is not None:
                    try:
                        session.close()
                    except Exception:
                        pass
                return _record_transient_error(
                    lock, token, store, active_sender, attempts_used=attempts_used
                )

            if report.outcome is LoginOutcome.AUTHENTICATED:
                authenticated_session = session
                break

            try:
                session.close()
            except Exception:
                pass

            if report.outcome is LoginOutcome.CAPTCHA_BLOCKED:
                return WorkerResult(
                    WorkerStatus.CAPTCHA_BLOCKED,
                    attempts_used=attempts_used,
                )
            if report.outcome is LoginOutcome.TRANSIENT_ERROR:
                return _record_transient_error(
                    lock, token, store, active_sender, attempts_used=attempts_used
                )
            if report.outcome is not LoginOutcome.REJECTED:
                return _record_transient_error(
                    lock, token, store, active_sender, attempts_used=attempts_used
                )

            attempts_used += 1
            if not lock.renew(token):
                return WorkerResult(WorkerStatus.LEASE_LOST, attempts_used=attempts_used)
            owned, transition = lock.update_state(
                token,
                store,
                lambda current: (current.record_auth_failure(), current.auth_paused),
            )
            if not owned:
                return WorkerResult(WorkerStatus.LEASE_LOST, attempts_used=attempts_used)
            notify, paused = transition
            if paused:
                if notify:
                    return _deliver_pending_auth_notice(
                        lock,
                        token,
                        store,
                        active_sender,
                        attempts_used=attempts_used,
                    )
                return WorkerResult(
                    WorkerStatus.AUTH_PAUSED,
                    attempts_used=attempts_used,
                )

        if authenticated_session is None:
            return WorkerResult(WorkerStatus.TRANSIENT_ERROR, attempts_used=attempts_used)

        if not lock.renew(token):
            return WorkerResult(WorkerStatus.LEASE_LOST, attempts_used=attempts_used)
        owned, _ = lock.update_state(
            token,
            store,
            lambda current: current.record_auth_success(),
        )
        if not owned:
            return WorkerResult(WorkerStatus.LEASE_LOST, attempts_used=attempts_used)

        try:
            if not lock.renew(token):
                return WorkerResult(WorkerStatus.LEASE_LOST, attempts_used=attempts_used)
            slots = _fingerprinted_slots(
                authenticated_session.read_slots(settings.service_id, settings.specialty_id)
            )
        except Exception:
            return _record_transient_error(
                lock, token, store, active_sender, attempts_used=attempts_used
            )

        unique_slots = []
        seen_fingerprints = set()
        for slot in slots:
            if slot.fingerprint not in seen_fingerprints:
                seen_fingerprints.add(slot.fingerprint)
                unique_slots.append(slot)
        fingerprints = [slot.fingerprint for slot in unique_slots]
        unseen_fingerprints = set(store.load().unseen(fingerprints))
        unseen_slots = [
            slot for slot in unique_slots if slot.fingerprint in unseen_fingerprints
        ]
        if not unseen_slots:
            if not lock.renew(token):
                return WorkerResult(
                    WorkerStatus.LEASE_LOST,
                    attempts_used=attempts_used,
                    slots_seen=len(slots),
                )
            owned, _ = lock.update_state(token, store, lambda current: current.record_success())
            if not owned:
                return WorkerResult(
                    WorkerStatus.LEASE_LOST,
                    attempts_used=attempts_used,
                    slots_seen=len(slots),
                )
            status = WorkerStatus.NO_SLOTS if not slots else WorkerStatus.AUTHENTICATED
            return WorkerResult(status, attempts_used=attempts_used, slots_seen=len(slots))

        if not lock.renew(token):
            return WorkerResult(
                WorkerStatus.LEASE_LOST,
                attempts_used=attempts_used,
                slots_seen=len(slots),
            )
        try:
            active_sender.send(availability_email(unseen_slots))
        except Exception:
            return _record_transient_error(
                lock, token, store, active_sender, attempts_used=attempts_used
            )
        if not lock.renew(token):
            return WorkerResult(
                WorkerStatus.LEASE_LOST,
                attempts_used=attempts_used,
                slots_seen=len(slots),
            )
        owned, _ = lock.update_state(
            token,
            store,
            lambda current: (
                current.mark_notified([slot.fingerprint for slot in unseen_slots]),
                current.record_success(),
            ),
        )
        if not owned:
            return WorkerResult(
                WorkerStatus.LEASE_LOST,
                attempts_used=attempts_used,
                slots_seen=len(slots),
            )
        return WorkerResult(
            WorkerStatus.SLOTS_NOTIFIED,
            attempts_used=attempts_used,
            slots_seen=len(slots),
            notification_sent=True,
        )
    finally:
        if authenticated_session is not None:
            try:
                authenticated_session.close()
            except Exception:
                pass
        lock.release(token)


def _resolve_sender(
    sender: EmailSender | None,
    sender_factory: EmailSenderFactory | None,
) -> EmailSender:
    if sender is not None:
        return sender
    if sender_factory is None:
        raise ConfigurationError("a host EmailSender factory is required")
    return sender_factory()


if __name__ == "__main__":
    raise SystemExit(main())
