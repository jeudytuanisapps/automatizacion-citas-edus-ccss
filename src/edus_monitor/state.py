from dataclasses import dataclass, field
import json
from pathlib import Path


@dataclass
class MonitorState:
    notified: set[str] = field(default_factory=set)
    auth_notice_sent: bool = False
    consecutive_errors: int = 0

    def unseen(self, fingerprints: list[str]) -> list[str]:
        return [value for value in fingerprints if value not in self.notified]

    def mark_notified(self, fingerprints: list[str]) -> None:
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
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return MonitorState(
            notified=set(data.get("notified", [])),
            auth_notice_sent=bool(data.get("auth_notice_sent", False)),
            consecutive_errors=int(data.get("consecutive_errors", 0)),
        )

    def save(self, state: MonitorState) -> None:
        payload = {
            "notified": sorted(state.notified),
            "auth_notice_sent": state.auth_notice_sent,
            "consecutive_errors": state.consecutive_errors,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.path)
