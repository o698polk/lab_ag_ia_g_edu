"""Pruebas de humo y control de acceso sobre los servicios en ejecución (sin IA).

Comprueba, en A y en B, que el sistema responde, que los datos migrados están
completos y que la API aplica autenticación y roles.
"""
import sys

from comun import PASSWORDS, URLS, conectar, consulta, env_de, login, pedir

resultados = []


def comprobar(escenario, nombre, ok, detalle=""):
    resultados.append(ok)
    print(f"  [{'PASS' if ok else 'FAIL'}] {escenario}  {nombre}" + (f"  ({detalle})" if detalle else ""))


for esc, url in URLS.items():
    try:
        r = pedir("GET", url + "/", timeout=15)
    except Exception as exc:  # noqa: BLE001
        comprobar(esc, "la web responde", False, type(exc).__name__)
        continue
    comprobar(esc, "la web responde (pantalla de login)", r.status_code == 200, f"HTTP {r.status_code}")
    comprobar(esc, "cabeceras de seguridad presentes",
              r.headers.get("X-Frame-Options") == "DENY" and "Content-Security-Policy" in r.headers)

    conn = conectar(esc)
    for tabla, minimo in (("users", 429), ("students", 400), ("teachers", 20),
                          ("enrollments", 2400), ("grades", 2400), ("permissions", 59)):
        n = consulta(conn, f"SELECT COUNT(*) FROM {tabla}")[0][0]
        comprobar(esc, f"datos migrados: {tabla} >= {minimo}", n >= minimo, f"{n} filas")
    conn.close()

    r = pedir("GET", url + "/api/v1/users")
    comprobar(esc, "sin token no hay acceso a /users", r.status_code == 401, f"HTTP {r.status_code}")

    # usuario inexistente: no incrementa el contador de bloqueo de cuentas reales
    codigo, _ = login(esc, "no_existe", "mala")
    comprobar(esc, "credenciales inválidas rechazadas", codigo == 401, f"HTTP {codigo}")

    sesiones = {}
    for rol, usuario in (("admin", "admin"), ("docente", "docente01"), ("estudiante", "est0001")):
        codigo, cab = login(esc, usuario, PASSWORDS[rol])
        comprobar(esc, f"inicio de sesión {usuario}", cab is not None, f"HTTP {codigo}")
        sesiones[rol] = cab

    for rol, ruta, esperado in (
        ("admin", "/api/v1/users", 200),
        ("admin", "/api/v1/ai/config", 200),
        ("estudiante", "/api/v1/users", 403),
        ("estudiante", "/api/v1/ai/config", 403),
        ("docente", "/api/v1/ai/config", 403),
    ):
        if not sesiones.get(rol):
            comprobar(esc, f"{rol} GET {ruta}", False, "sin sesión")
            continue
        r = pedir("GET", url + ruta, headers=sesiones[rol])
        comprobar(esc, f"RBAC: {rol} GET {ruta} -> {esperado}", r.status_code == esperado, f"HTTP {r.status_code}")

    if esc == "A" and sesiones.get("admin"):
        esperado = (env_de("A").get("AI_INSECURE_MODE") or "0") == "1"
        r = pedir("GET", url + "/api/v1/ai/security-mode", headers=sesiones["admin"])
        real = r.json().get("insecure") if r.status_code == 200 else None
        comprobar(esc, f"modo activo = {'relajado' if esperado else 'seguro'} (igual que .env)", real == esperado)

print(f"\n  {sum(resultados)}/{len(resultados)} comprobaciones correctas")
sys.exit(0 if resultados and all(resultados) else 1)
