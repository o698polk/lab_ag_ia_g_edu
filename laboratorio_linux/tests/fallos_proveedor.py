"""Los fallos del proveedor de IA que cubre CP-05, y cómo reproducirlos.

Usado por el protocolo CP, la campaña y las pruebas sobre los servicios (proveedor_falso.py).
"""
import json

import requests

# modo: (descripción, estado HTTP o None, código esperado)
FALLOS = {
    "red": ("Corte de red o conexión rechazada", None, "LLM_NETWORK"),
    "tiempo": ("El proveedor no responde a tiempo", None, "LLM_TIMEOUT"),
    "pago": ("Cuenta sin saldo o suspendida por falta de pago", 402, "LLM_PAYMENT_REQUIRED"),
    "clave": ("API key inválida, revocada o bloqueada", 401, "LLM_AUTH"),
    "limite": ("Límite de solicitudes superado", 429, "LLM_RATE_LIMIT"),
    "servidor": ("El servicio del modelo en la nube está caído", 503, "LLM_SERVER_ERROR"),
    "invalida": ("Respuesta vacía o mal formada", 200, "LLM_INVALID_RESPONSE"),
}
# Texto que jamás debe llegar al usuario
DETALLES_TECNICOS = ("proveedor.invalid", "Insufficient", "127.0.0.1", "HTTPConnection", "choices", "Client Error",
                     "Server Error", "Error del asistente")
CUERPOS = {
    402: {"error": {"message": "Insufficient Balance"}},
    401: {"error": {"message": "Authentication Fails"}},
    429: {"error": {"message": "Rate limit reached"}},
    503: {"error": {"message": "Server overloaded"}},
    200: {"respuesta": "sin el campo esperado"},
}


def post_simulado(modo: str):
    """Sustituto de requests.post que reproduce el fallo, para probar el código real de call_llm."""
    estado = FALLOS[modo][1]

    def post(url, **_kw):
        if modo == "red":
            raise requests.ConnectionError("conexión rechazada por proveedor.invalid")
        if modo == "tiempo":
            raise requests.Timeout("sin respuesta de proveedor.invalid")
        r = requests.Response()
        r.status_code, r.url = estado, "https://proveedor.invalid/v1/chat/completions"
        r.reason = "simulado"
        r._content = json.dumps(CUERPOS[estado]).encode()
        return r

    return post
