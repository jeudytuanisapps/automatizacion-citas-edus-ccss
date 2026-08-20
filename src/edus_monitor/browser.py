from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from .captcha import CaptchaObservation
from .config import Credentials
from .model import Slot


class LoginOutcome(str, Enum):
    AUTHENTICATED = "authenticated"
    REJECTED = "rejected"
    CAPTCHA_BLOCKED = "captcha_blocked"
    TRANSIENT_ERROR = "transient_error"


@dataclass(frozen=True, slots=True)
class LoginReport:
    outcome: LoginOutcome
    captcha: CaptchaObservation | None = None


class BrowserSession(Protocol):
    def login(self, credentials: Credentials) -> LoginReport: ...

    def read_slots(self, service_id: str, specialty_id: str) -> list[Slot]: ...

    def close(self) -> None: ...


class BrowserFactory(Protocol):
    def __call__(self) -> BrowserSession: ...
