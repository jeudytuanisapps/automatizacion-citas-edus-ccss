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
        "[CITA EDUS] login pausado tras 3 intentos",
        "El login automático de EDUS falló tres veces y el scheduled job quedó pausado por completo. "
        "Mientras esté pausado no se intentará iniciar sesión ni se revisarán citas. "
        "Revise el acceso y, cuando autorice reanudar el job, ejecute "
        "`python -m edus_monitor.cli resume-auth`. "
        "El siguiente login y el reconocimiento del CAPTCHA serán automáticos; no requieren su aprobación. "
        "No envíe su clave ni el CAPTCHA por correo.",
    )


def error_email(detail: str) -> Email:
    return Email(
        "[CITA EDUS] el monitor falló tres veces",
        "El monitor acumuló tres errores consecutivos. Revise la tarea de Codex.",
    )
