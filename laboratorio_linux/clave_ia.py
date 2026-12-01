"""Guarda (cifrada) o borra la API key de IA en la base del escenario actual.

Se ejecuta con el directorio backend del escenario como directorio de trabajo.
La clave entra por la entrada estándar para que no aparezca en la lista de procesos.
"""
import os
import sys

sys.path.insert(0, os.getcwd())

from run import app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import AIConfig  # noqa: E402
from app.services.crypto import encrypt_value  # noqa: E402

accion = sys.argv[1]
modelo = sys.argv[2] if len(sys.argv) > 2 else ""

with app.app_context():
    cfg = AIConfig.query.first()
    if not cfg:
        cfg = AIConfig()
        db.session.add(cfg)
    if accion == "guardar":
        clave = sys.stdin.read().strip()
        cfg.api_key_encrypted = encrypt_value(clave)
        cfg.is_enabled = True
        if modelo:
            cfg.model = modelo
    else:
        cfg.api_key_encrypted = None
        cfg.is_enabled = False
    db.session.commit()
    nombre = os.getcwd().split("escenario")[-1][0]
    estado = "guardada" if accion == "guardar" else "eliminada"
    print(f"Escenario {nombre}: clave {estado} (modelo {cfg.model}).")
