import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping


OFFICIAL_URL = "https://edus.ccss.sa.cr/eduscitasweb/"


class ConfigurationError(ValueError):
    """Raised when required worker configuration is absent or invalid."""


@dataclass(frozen=True, slots=True)
class Credentials:
    cedula: str = field(repr=False)
    clave: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class WorkerSettings:
    state_path: Path
    credentials: Credentials
    official_url: str = OFFICIAL_URL
    service_id: str = "27"
    specialty_id: str = "27055"
    headless: bool = True

    @classmethod
    def from_environment(
        cls, environ: Mapping[str, str] | None = None
    ) -> "WorkerSettings":
        values = os.environ if environ is None else environ
        cedula = values.get("EDUS_CEDULA", "")
        clave = values.get("EDUS_CLAVE", "")
        if not cedula.strip() or not clave.strip():
            raise ConfigurationError("EDUS credentials are required")
        state_path = values.get("EDUS_MONITOR_STATE", ".edus-monitor-state.json")
        return cls(state_path=Path(state_path), credentials=Credentials(cedula, clave))
