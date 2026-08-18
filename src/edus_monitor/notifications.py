from dataclasses import dataclass

from .model import Slot


@dataclass(frozen=True, slots=True)
class Email:
    subject: str
    body: str


def availability_email(slots: list[Slot]) -> Email:
    lines = ["Hay cupos nuevos de Odontología General:", ""]
    for slot in slots:
        lines.append(f"- {slot.date}, {slot.time}; {slot.clinic}; {slot.professional}")
    lines.extend(["", "Responda en la tarea de Codex para elegir un cupo. No se reservó ninguna cita."])
    return Email("[CITA EDUS] cupos de Odontología disponibles", "\n".join(lines))


def reauth_email() -> Email:
    return Email(
        "[CITA EDUS] se requiere iniciar sesión",
        "La sesión de EDUS expiró. Abra la tarea de Codex para iniciar sesión y complete el CAPTCHA para reanudar el monitor.",
    )


def error_email(detail: str) -> Email:
    return Email(
        "[CITA EDUS] el monitor falló tres veces",
        "El monitor acumuló tres errores consecutivos. Revise la tarea de Codex.",
    )
