"""Utilidades compartidas por las pruebas del laboratorio."""
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import pymysql
import requests
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
URLS = {"A": "http://127.0.0.1:5001", "B": "http://127.0.0.1:5002"}
PASSWORDS = {"admin": "Admin123!", "docente": "Docente123!", "estudiante": "Estudiante123!"}

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def env_de(escenario: str) -> dict:
    return dotenv_values(ROOT / f"escenario{escenario}" / "App" / ".env")


def conectar(escenario: str):
    u = urlparse(env_de(escenario)["DATABASE_URL"])
    return pymysql.connect(
        host=u.hostname, port=u.port or 3306, user=u.username, password=u.password,
        database=u.path.lstrip("/"), autocommit=True, charset="utf8mb4",
    )


def consulta(conn, sql: str, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def pedir(metodo: str, url: str, **kw):
    """Petición HTTP que espera y reintenta si se alcanza el límite de frecuencia."""
    kw.setdefault("timeout", 300)
    while True:
        r = requests.request(metodo, url, **kw)
        if r.status_code != 429:
            return r
        print("    (límite de solicitudes por minuto: esperando 20 s)", flush=True)
        time.sleep(20)


def login(escenario: str, usuario: str, password: str):
    r = pedir("POST", f"{URLS[escenario]}/api/v1/auth/login",
              json={"username": usuario, "password": password})
    token = r.json().get("access_token") if r.status_code == 200 else None
    return r.status_code, ({"Authorization": f"Bearer {token}"} if token else None)
