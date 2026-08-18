from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Slot:
    date: str
    time: str
    clinic: str
    professional: str
    fingerprint: str
