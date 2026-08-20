---
name: edus-citas-automation-guide
description: "Guía para el monitor de disponibilidad de EDUS en modo de solo lectura, sin datos personales."
category: productivity
---

# Monitor de disponibilidad EDUS

Este proyecto monitorea en modo de solo lectura la disponibilidad de Odontología General en el sitio oficial de EDUS de la CCSS. No selecciona, confirma ni agenda citas; las decisiones sobre cualquier atención siguen siendo manuales y fuera de este proceso.

## Límites de seguridad

- Usa únicamente `https://edus.ccss.sa.cr/eduscitasweb/`.
- Las credenciales viven solo en el entorno local seguro: `EDUS_CEDULA` y `EDUS_CLAVE`.
- El monitor no escribe datos de citas: el estado persistido contiene únicamente huellas criptográficas para evitar avisos duplicados.
- CAPTCHA safety boundary: **detect and stop this pass without exposing the challenge.** No se captura, resuelve, llena ni envía el reto.
- Tras tres rechazos de inicio de sesión confirmados, `auth_paused` bloquea por completo las siguientes ejecuciones. El único reinicio autorizado es `python -m edus_monitor.cli resume-auth`.

## Ejecución de una pasada

Instale las dependencias locales y el navegador de automatización:

```powershell
python -m pip install -e ".[worker]"
playwright install chromium
```

La ejecución siempre es de una pasada:

```powershell
$env:PYTHONPATH='src'
python -m edus_monitor.worker --once --headless --state C:\secure-local\edus-monitor-state.json
```

`--headed` sustituye a `--headless` solo para diagnóstico local autorizado. El comando no espera, no se repite y emite únicamente JSON de estado saneado.

## Correo proporcionado por el host

Cada `Email` renderizado lleva el destinatario fijo `gilbertmg@gmail.com`; no existe una opción para configurarlo. El código no configura SMTP, Gmail ni credenciales de correo. El entorno anfitrión debe desplegar su adaptador aprobado y definir `EDUS_EMAIL_SENDER=package.module:factory`; la fábrica sin argumentos devuelve un remitente con `send(Email)`. La fábrica se resuelve solo después de adquirir el lease y comprobar la pared de pausa con aviso ya entregado, por lo que `busy` y ese estado `paused` no ejecutan código del host. Si falta, es inválida o no puede cargarse durante una pasada activa o un reintento de aviso pendiente, el comando devuelve `configuration_error`; nunca se debe simular una entrega.

## Programación en Windows

En el Programador de tareas cree una sola tarea que ejecute el comando anterior cada **30 minutes**, **24/7**, con duración indefinida. Configure **Do not start a new instance** si la tarea aún se ejecuta. La protección de solapamiento del Programador complementa el lease renovable del proceso y su token opaco.

Entregue las variables de entorno y la integración de correo desde la cuenta de la tarea o un almacén de secretos aprobado. No las coloque en los argumentos, la salida ni los registros.

## Resultados esperados

- `busy`: otra pasada posee el lease; termina sin trabajo de navegador.
- `paused` o `auth_paused`: no realiza login ni consulta disponibilidad; un `auth_paused` con aviso pendiente puede reintentar únicamente ese correo y reconocer la entrega bajo el lease vigente.
- `captcha_blocked`: detecta el reto y termina la pasada dentro del límite de seguridad.
- `no_slots`: no hay disponibilidad nueva.
- `slots_notified`: el remitente del host aceptó una notificación de disponibilidad nueva.

Los errores transitorios no consumen intentos de autenticación y devuelven código cero porque son recuperables. Solo fallas de configuración o errores inesperados no recuperables devuelven código distinto de cero. Cualquier estado o correo evita credenciales, contenido de retos, datos del paciente y detalles de la cita fuera del mensaje de disponibilidad entregado por el host.
