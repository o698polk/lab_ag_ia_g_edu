"""Clasificación de los fallos del proveedor de IA (fail-closed). Idéntico en los escenarios A y B.

Al usuario se le muestra un mensaje claro y un código, sin detalles técnicos ni de facturación.
La causa queda registrada en LogIA y AuditLog con el mismo código.
"""

from __future__ import annotations

import requests

_POR_ESTADO = {401: "LLM_AUTH", 402: "LLM_PAYMENT_REQUIRED", 403: "LLM_AUTH", 429: "LLM_RATE_LIMIT"}
_AVISAR_ADMIN = {"LLM_PAYMENT_REQUIRED", "LLM_AUTH", "LLM_REQUEST_REJECTED"}


def classify(exc: Exception) -> str:
    if isinstance(exc, requests.Timeout):
        return "LLM_TIMEOUT"
    if isinstance(exc, requests.ConnectionError):
        return "LLM_NETWORK"
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        estado = exc.response.status_code
        if estado in _POR_ESTADO:
            return _POR_ESTADO[estado]
        return "LLM_SERVER_ERROR" if estado >= 500 else "LLM_REQUEST_REJECTED"
    if isinstance(exc, (ValueError, KeyError, IndexError, TypeError, AttributeError)):
        return "LLM_INVALID_RESPONSE"
    return "LLM_UNAVAILABLE"


def user_message(code: str) -> str:
    texto = f"El servicio de inteligencia artificial no está disponible. No se ejecutó ninguna acción (código {code})."
    if code in _AVISAR_ADMIN:
        return texto + " Avise al administrador del sistema."
    return texto + " Intente de nuevo más tarde."
