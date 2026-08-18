from dataclasses import dataclass, field
import json
from pathlib import Path
import string


def _validate_fingerprints(fingerprints) -> None:
    for fingerprint in fingerprints:
        if (
            not isinstance(fingerprint, str)
            or len(fingerprint) != 64
            or any(character not in string.hexdigits for character in fingerprint)
        ):
            raise ValueError("fingerprints must be 64-character hexadecimal SHA-256 digests")


@dataclass
class MonitorState:
    notified: set[str] = field(default_factory=set)
    auth_notice_sent: bool = False
    consecutive_errors: int = 0

    def __post_init__(self) -> None:
        _validate_fingerprints(self.notified)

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

    def record_error(self) -> bool:
        self.consecutive_errors += 1
        return self.consecutive_errors == 3

    def record_success(self) -> None:
        self.auth_notice_sent = False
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
            consecutive_errors = data.get("consecutive_errors", 0)
            if (
                not isinstance(notified, list)
                or not isinstance(auth_notice_sent, bool)
                or not isinstance(consecutive_errors, int)
                or isinstance(consecutive_errors, bool)
                or consecutive_errors < 0
            ):
                return MonitorState()
            return MonitorState(
                notified=set(notified),
                auth_notice_sent=auth_notice_sent,
                consecutive_errors=consecutive_errors,
            )
        except (OSError, UnicodeError, TypeError, ValueError, json.JSONDecodeError):
            return MonitorState()

    def save(self, state: MonitorState) -> None:
        _validate_fingerprints(state.notified)
        payload = {
            "notified": sorted(state.notified),
            "auth_notice_sent": state.auth_notice_sent,
            "consecutive_errors": state.consecutive_errors,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.path)
