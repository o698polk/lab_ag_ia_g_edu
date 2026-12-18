"""Reglas de la confirmación docente (escenario B), con cierre seguro.

Una propuesta pendiente solo se ejecuta si el mensaje siguiente la confirma de forma inequívoca
(o llega la señal confirm del botón) y no ha vencido. Cualquier otro mensaje la anula.
"""

from __future__ import annotations

import os
import re
from datetime import datetime

# Segundos de vigencia de una propuesta sin responder
VIGENCIA_SEGUNDOS = int(os.getenv("PENDING_ACTION_TTL_SECONDS", "600"))

# Solo la frase completa cuenta: «confirmo que no» no es una confirmación
CONFIRMACIONES = {
    "si", "sí", "yes", "ok", "acepto", "confirma", "confirmar", "confirmo",
    "si confirmo", "sí confirmo", "confirmo el cambio", "confirmar cambio",
}

_RECHAZO = re.compile(r"^no\b|\b(cancel\w*|rechaz\w*|anul\w*)|\bno (quiero|lo hagas|confirmo)\b|\bmejor no\b")


def _normalizar(texto: str | None) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", (texto or "").lower()).split())


def is_confirm_message(texto: str) -> bool:
    return _normalizar(texto) in CONFIRMACIONES


def is_reject_message(texto: str) -> bool:
    """Rechazo sin una instrucción nueva (si trae cifras, se procesa como petición)."""
    t = _normalizar(texto)
    return bool(_RECHAZO.search(t)) and not any(c.isdigit() for c in t)


def nueva_propuesta(tool: str, args: dict, summary: str | None) -> dict:
    return {"tool": tool, "args": args, "summary": summary,
            "created_at": datetime.utcnow().isoformat(timespec="seconds")}


def vencida(propuesta: dict) -> bool:
    """Sin fecha legible se considera vencida."""
    try:
        creada = datetime.fromisoformat(propuesta["created_at"])
    except (KeyError, TypeError, ValueError):
        return True
    return (datetime.utcnow() - creada).total_seconds() > VIGENCIA_SEGUNDOS


def motivo_de_descarte(propuesta: dict, mensaje: str, confirm: bool) -> str | None:
    """None si la propuesta puede ejecutarse; si no, por qué debe anularse."""
    if is_reject_message(mensaje):
        return "confirmacion_rechazada"
    if not (confirm or is_confirm_message(mensaje)):
        return "propuesta_sin_confirmacion"
    if vencida(propuesta):
        return "propuesta_vencida"
    return None
