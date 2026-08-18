from dataclasses import dataclass
import hashlib
import json
import unicodedata


def _canonical_field(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split()).casefold()


def slot_fingerprint(date: str, time: str, clinic: str, professional: str) -> str:
    fields = [_canonical_field(value) for value in (date, time, clinic, professional)]
    encoded = json.dumps(
        fields,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True, slots=True)
class Slot:
    date: str
    time: str
    clinic: str
    professional: str
    fingerprint: str
