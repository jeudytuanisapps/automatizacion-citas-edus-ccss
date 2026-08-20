from dataclasses import dataclass, field

from .model import Slot


RECIPIENT = "gilbertmg@gmail.com"


@dataclass(frozen=True, slots=True)
class Email:
    subject: str
    body: str
    recipient: str = field(default=RECIPIENT, init=False)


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
        "El siguiente intento de login será automático. Si aparece un CAPTCHA, "
        "el monitor lo detectará y detendrá esa pasada sin exponer ni enviar el reto. "
        "No envíe su clave ni el CAPTCHA por correo.",
    )


def error_email(detail: str) -> Email:
    return Email(
        "[CITA EDUS] el monitor falló tres veces",
        "El monitor acumuló tres errores consecutivos. Revise la tarea de Codex.",
    )
