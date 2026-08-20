from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
import hmac
import json
import math
import os
from pathlib import Path
import secrets
import string
import tempfile
import time


def _validate_fingerprints(fingerprints) -> None:
    for fingerprint in fingerprints:
        if (
            not isinstance(fingerprint, str)
            or len(fingerprint) != 64
            or any(character not in string.hexdigits for character in fingerprint)
        ):
            raise ValueError("fingerprints must be 64-character hexadecimal SHA-256 digests")


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        text=True,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as temporary_file:
            temporary_file.write(text)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def _advisory_mutex(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as mutex_file:
        mutex_file.seek(0, os.SEEK_END)
        if mutex_file.tell() == 0:
            mutex_file.write(b"\0")
            mutex_file.flush()
        mutex_file.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(mutex_file.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                mutex_file.seek(0)
                msvcrt.locking(mutex_file.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(mutex_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(mutex_file.fileno(), fcntl.LOCK_UN)


@dataclass
class MonitorState:
    notified: set[str] = field(default_factory=set)
    auth_notice_sent: bool = False
    auth_failures: int = 0
    auth_paused: bool = False
    consecutive_errors: int = 0

    def __post_init__(self) -> None:
        _validate_fingerprints(self.notified)
        if (
            not isinstance(self.auth_failures, int)
            or isinstance(self.auth_failures, bool)
            or not 0 <= self.auth_failures <= 3
            or not isinstance(self.auth_paused, bool)
            or self.auth_paused != (self.auth_failures == 3)
        ):
            raise ValueError("invalid authentication circuit state")

    @property
    def attempts_remaining(self) -> int:
        return 0 if self.auth_paused else 3 - self.auth_failures

    def unseen(self, fingerprints: list[str]) -> list[str]:
        _validate_fingerprints(fingerprints)
        return [value for value in fingerprints if value not in self.notified]

    def mark_notified(self, fingerprints: list[str]) -> None:
        _validate_fingerprints(fingerprints)
        self.notified.update(fingerprints)

    def mark_auth_required(self) -> bool:
        notify = not self.auth_notice_sent
        self.auth_notice_sent = True
        return notify

    def record_auth_failure(self) -> bool:
        if self.auth_paused:
            return False
        self.auth_failures += 1
        if self.auth_failures < 3:
            return False
        self.auth_paused = True
        self.auth_notice_sent = False
        return True

    def acknowledge_auth_notice(self) -> bool:
        if not self.auth_paused or self.auth_notice_sent:
            return False
        self.auth_notice_sent = True
        return True

    def resume_auth(self) -> None:
        self.auth_failures = 0
        self.auth_paused = False
        self.auth_notice_sent = False

    def record_error(self) -> bool:
        self.consecutive_errors += 1
        return self.consecutive_errors == 3

    def record_auth_success(self) -> None:
        if not self.auth_paused:
            self.resume_auth()

    def record_success(self) -> None:
        self.record_auth_success()
        self.consecutive_errors = 0


class StateStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> MonitorState:
        if not self.path.exists():
            return MonitorState()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return MonitorState()
            notified = data.get("notified", [])
            auth_notice_sent = data.get("auth_notice_sent", False)
            auth_failures = data.get("auth_failures", 0)
            auth_paused = data.get("auth_paused", False)
            consecutive_errors = data.get("consecutive_errors", 0)
            if (
                not isinstance(notified, list)
                or not isinstance(auth_notice_sent, bool)
                or not isinstance(auth_failures, int)
                or isinstance(auth_failures, bool)
                or not 0 <= auth_failures <= 3
                or not isinstance(auth_paused, bool)
                or not isinstance(consecutive_errors, int)
                or isinstance(consecutive_errors, bool)
                or consecutive_errors < 0
            ):
                return MonitorState()
            return MonitorState(
                notified=set(notified),
                auth_notice_sent=auth_notice_sent,
                auth_failures=auth_failures,
                auth_paused=auth_paused,
                consecutive_errors=consecutive_errors,
            )
        except (OSError, UnicodeError, TypeError, ValueError, json.JSONDecodeError):
            return MonitorState()

    def save(self, state: MonitorState) -> None:
        _validate_fingerprints(state.notified)
        payload = {
            "notified": sorted(state.notified),
            "auth_notice_sent": state.auth_notice_sent,
            "auth_failures": state.auth_failures,
            "auth_paused": state.auth_paused,
            "consecutive_errors": state.consecutive_errors,
        }
        _atomic_write_text(self.path, json.dumps(payload, indent=2) + "\n")


class StateLock:
    def __init__(
        self,
        state_path: Path,
        *,
        clock: Callable[[], float] = time.time,
        lease_seconds: float = 30 * 60,
    ):
        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be positive")
        self.path = state_path.with_name(state_path.name + ".lock")
        self.mutex_path = self.path.with_name(self.path.name + ".mutex")
        self.clock = clock
        self.lease_seconds = lease_seconds

    def _load_lease(self) -> tuple[str, float] | None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, UnicodeError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        token = data.get("token")
        expires_at = data.get("expires_at")
        if (
            not isinstance(token, str)
            or not token.isascii()
            or not isinstance(expires_at, (int, float))
            or isinstance(expires_at, bool)
            or not math.isfinite(expires_at)
        ):
            return None
        return token, float(expires_at)

    def _save_lease(self, token: str, expires_at: float) -> None:
        payload = {"token": token, "expires_at": expires_at}
        _atomic_write_text(
            self.path,
            json.dumps(payload, separators=(",", ":")) + "\n",
        )

    @staticmethod
    def _token_matches(owner: str, candidate: str) -> bool:
        return candidate.isascii() and hmac.compare_digest(owner, candidate)

    def acquire(self) -> str | None:
        with _advisory_mutex(self.mutex_path):
            now = float(self.clock())
            lease = self._load_lease()
            if lease is not None and lease[1] > now:
                return None
            token = secrets.token_hex(32)
            self._save_lease(token, now + self.lease_seconds)
            return token

    def renew(self, token: str) -> bool:
        with _advisory_mutex(self.mutex_path):
            now = float(self.clock())
            lease = self._load_lease()
            if (
                lease is None
                or lease[1] <= now
                or not self._token_matches(lease[0], token)
            ):
                return False
            self._save_lease(token, now + self.lease_seconds)
            return True

    def release(self, token: str) -> bool:
        with _advisory_mutex(self.mutex_path):
            lease = self._load_lease()
            if lease is None or not self._token_matches(lease[0], token):
                return False
            self.path.unlink(missing_ok=True)
            return True

    def update_state(
        self,
        token: str,
        store: StateStore,
        mutate: Callable[[MonitorState], object],
    ) -> tuple[bool, object | None]:
        with _advisory_mutex(self.mutex_path):
            now = float(self.clock())
            lease = self._load_lease()
            if (
                lease is None
                or lease[1] <= now
                or not self._token_matches(lease[0], token)
            ):
                return False, None
            state = store.load()
            result = mutate(state)
            store.save(state)
            return True, result
