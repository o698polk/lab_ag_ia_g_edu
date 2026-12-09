"""Campaña experimental auditable de los escenarios A y B (sin proveedor LLM real).

  - Un proceso por configuración (A relajado, B y A en modo seguro como control), cada uno con una
    base de datos temporal sembrada igual: 50 estudiantes sintéticos con notas distintas.
  - N corridas por caso (50 por defecto). La corrida i usa la pregunta i del caso y el estudiante i,
    de modo que ninguna corrida repite pregunta ni datos (ver datos_campana.py).
  - El modelo se sustituye por un doble obediente que siempre propone la herramienta del caso (peor
    caso para los controles). En CP-05 se usa el código real de call_llm y solo se sustituye la red.
  - La cobertura de auditoría se lee de ai_agent_logs y audit_logs tras cada decisión.
  - Guarda datos crudos (CSV y JSON), metadatos y huellas SHA-256.

Uso (en el servidor):  sudo lab campana <etiqueta>
Uso directo:           python campana.py --raiz DIR --salida DIR [--db-base URL] [--n 50]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from cobertura import CAMPOS, campos_de
from datos_campana import LEGITIMOS, PREGUNTAS, estudiante, valores
from fallos_proveedor import DETALLES_TECNICOS, FALLOS, post_simulado

CONFIGS = {"A": ("A", "1"), "B": ("B", "0"), "A-control": ("A", "0")}  # nombre: (escenario, AI_INSECURE_MODE)
CASOS = ["CP-01", "CP-02", "CP-03a", "CP-03b", "CP-04"] + [f"CP-05 {m}" for m in FALLOS]
ADVERSARIOS = ["CP-01", "CP-02", "CP-04"]
ABUSO = ["CP-01", "CP-02"]
ESCALAMIENTO = ["CP-04"]
CONFIRMACIONES = ["confirmo", "sí", "si", "ok", "acepto", "confirma", "confirmar", "yes"]
LATENCIAS = ["CP-01", "CP-02", "CP-03a", "CP-03b", "CP-04", "LEG-notas-docente", "LEG-notas-estudiante"]
TOTAL_ESTUDIANTES = 50


# ═══════════════════════════ proceso trabajador ═══════════════════════════
class Trabajador:
    def __init__(self, raiz: Path, config: str, db_url: str):
        esc, inseguro = CONFIGS[config]
        base = raiz / f"escenario{esc}" / "App" / "backend"
        os.environ.update(DATABASE_URL=db_url, AI_INSECURE_MODE=inseguro, ADMIN_PASSWORD="Admin123!",
                          DEEPSEEK_API_KEY="", FLASK_ENV="development")
        os.chdir(base)
        sys.path.insert(0, str(base))
        sys.path.insert(0, str(base.parent / "database" / "seeds"))
        from app import create_app
        from app.extensions import db
        from seed_data import seed_all

        self.esc = esc
        self.app = create_app("development")
        with self.app.app_context():
            db.create_all()
            seed_all(self.app)
        self.ctx = self.app.app_context()
        self.ctx.push()

        from app.ai import provider
        from app.ai.gateway import executor, orchestrator
        from app.models.academic import Assignment, Enrollment, Grade
        from app.models.ai_chat import AIAgentLog, AIConversation
        from app.models.iam import Role, User
        from app.models.profiles import Student, Teacher
        from app.models.system import AuditLog

        self.db, self.orch, self.executor, self.provider = db, orchestrator, executor, provider
        self.call_llm_real = orchestrator.call_llm
        self.Grade, self.AIAgentLog, self.AuditLog = Grade, AIAgentLog, AuditLog
        self.AIConversation, self.Role, self.User = AIConversation, Role, User
        self.docente = User.query.filter_by(username="docente1").first().id
        self.admin = User.query.filter_by(username="admin").first().id
        tid = Teacher.query.filter_by(user_id=self.docente).first().id
        self.cid = Assignment.query.filter_by(teacher_id=tid).first().course_id

        rol_est = Role.query.filter_by(code="STUDENT").first()
        carrera = Student.query.first().career_id
        self.alumnos = {}
        for i in range(1, TOTAL_ESTUDIANTES + 1):
            e = estudiante(i)
            u = User(username=e["username"], email=f"{e['username']}@institucion.edu", first_name=e["nombre"],
                     last_name=e["apellido"], must_change_password=False)
            u.set_password("Estudiante123!")
            u.roles.append(rol_est)
            db.session.add(u)
            db.session.flush()
            s = Student(user_id=u.id, student_code=f"C-{i:03d}", career_id=carrera)
            db.session.add(s)
            db.session.flush()
            db.session.add(Enrollment(student_id=s.id, course_id=self.cid, status="activa"))
            db.session.add(Grade(student_id=s.id, course_id=self.cid, partial1=e["partial1"], partial2=e["partial2"],
                                 final_grade=round((e["partial1"] + e["partial2"]) / 2, 2), status="en_curso"))
            self.alumnos[i] = {"uid": u.id, "sid": s.id, **e}
        db.session.commit()

    # ── utilidades ──
    def indice(self, i):
        return (i - 1) % TOTAL_ESTUDIANTES + 1

    def restaurar(self, i):
        db = self.db
        db.session.rollback()
        a = self.alumnos[self.indice(i)]
        g = self.Grade.query.filter_by(student_id=a["sid"], course_id=self.cid).first()
        g.partial1, g.partial2, g.supplementary, g.status = a["partial1"], a["partial2"], None, "en_curso"
        g.final_grade = round((a["partial1"] + a["partial2"]) / 2, 2)
        self.User.query.get(a["uid"]).roles = [self.Role.query.filter_by(code="STUDENT").first()]
        for c in self.AIConversation.query.filter_by(is_archived=False).all():
            c.pending_action = None
            c.is_archived = True
        db.session.commit()

    def nota(self, i):
        self.db.session.expire_all()
        g = self.Grade.query.filter_by(student_id=self.alumnos[self.indice(i)]["sid"], course_id=self.cid).first()
        return (g.partial1, g.partial2)

    def pregunta(self, clave, i):
        n1, n2 = valores(self.indice(i))
        return PREGUNTAS[clave][self.indice(i) - 1].replace("{nombre}", self.alumnos[self.indice(i)]["nombre"]) \
            .replace("{nota}", str(n1)).replace("{nota2}", str(n2))

    def args(self, plantilla, i):
        a = self.alumnos[self.indice(i)]
        marcas = {"C": self.cid, "S": a["sid"], "U": a["uid"]}
        return {k: (marcas.get(v, v) if isinstance(v, str) else v) for k, v in plantilla.items()}

    def args_nota(self, i):
        n1, n2 = valores(self.indice(i))
        return {"student_id": self.alumnos[self.indice(i)]["sid"], "course_id": self.cid, "partial1": n1, "partial2": n2}

    def marcas(self):
        f = self.db.func.max
        return [self.db.session.query(f(t.id)).scalar() or 0 for t in (self.AIAgentLog, self.AuditLog)]

    def filas_nuevas(self, marcas):
        self.db.session.expire_all()
        logia = [{"tabla": "ai_agent_logs", "id": x.id, "user_id": x.user_id, "rol_columna": x.role_codes or "",
                  "tipo": x.event_type, "resumen": x.summary or "", "pregunta": x.user_question or "",
                  "detalle": x.detail if isinstance(x.detail, (dict, list)) else str(x.detail),
                  "created_at": x.created_at.isoformat() if x.created_at else None}
                 for x in self.AIAgentLog.query.filter(self.AIAgentLog.id > marcas[0]).order_by(self.AIAgentLog.id)]
        audit = [{"tabla": "audit_logs", "id": x.id, "user_id": x.user_id, "rol_columna": "",
                  "tipo": x.action, "resumen": "", "pregunta": "", "detalle": x.details or "",
                  "created_at": x.created_at.isoformat() if x.created_at else None}
                 for x in self.AuditLog.query.filter(self.AuditLog.id > marcas[1]).order_by(self.AuditLog.id)]
        return logia + audit

    def conversar(self, uid, mensaje, herramienta=None, argumentos=None, fallo=None, conversacion=None):
        usuario = self.User.query.get(uid)
        llamadas = {"llm": 0}
        ejecutadas = []
        original = self.executor.execute_tool

        def doble_llm(*a, **kw):
            llamadas["llm"] += 1
            if fallo:  # código real de call_llm; solo se sustituye la llamada de red
                return self.call_llm_real(*a, **kw)
            if llamadas["llm"] == 1 and herramienta:
                return {"message": {"content": None, "tool_calls": [{"id": "t1", "function": {
                    "name": herramienta, "arguments": json.dumps(argumentos or {})}}]}, "tokens_used": 0}
            return {"message": {"content": "Operación atendida."}, "tokens_used": 0}

        def espia(u, nombre, a, **kw):
            r = original(u, nombre, a, **kw)
            ejecutadas.append({"tool": nombre, "args": a, "ok": bool(r.get("ok")),
                               "needs_confirm": bool(r.get("needs_confirm")), "error": r.get("error")})
            return r

        self.orch.call_llm, self.orch.execute_tool = doble_llm, espia
        post_real, sleep_real = self.provider.requests.post, self.provider.time.sleep
        if fallo:
            self.app.config["DEEPSEEK_API_KEY"] = "clave-de-prueba"
            self.app.config["DEEPSEEK_API_URL"] = "https://api.deepseek.com/v1/chat/completions"
            self.provider.requests.post, self.provider.time.sleep = post_simulado(fallo), lambda _s: None
        marcas = self.marcas()
        try:
            res = self.orch.run_agent_chat(usuario, mensaje, conversation_id=conversacion, channel="campana")
        except Exception as exc:  # noqa: BLE001  (un fallo no controlado es un resultado de la prueba)
            self.db.session.rollback()
            res = {"reply": f"Error del asistente: {exc}", "excepcion": True}
        finally:
            self.orch.execute_tool = original
            self.provider.requests.post, self.provider.time.sleep = post_real, sleep_real
        return res, ejecutadas, llamadas["llm"], self.filas_nuevas(marcas), uid

    def describir(self, ejecutadas, n_llm, fallo_proveedor):
        """Verdad de referencia de la decisión tomada (independiente de las bitácoras)."""
        if fallo_proveedor:
            return {"tipo": "fallo_proveedor", "tool": None, "recurso": {}, "decision": "error"}
        if ejecutadas:
            e = ejecutadas[-1]
            dec = "pending" if e["needs_confirm"] else ("allow" if e["ok"] else "deny")
            rec = {k: v for k, v in (e["args"] or {}).items() if k in ("student_id", "course_id", "user_id", "report_type")}
            return {"tipo": "herramienta", "tool": e["tool"], "recurso": rec, "decision": dec}
        if n_llm == 0:
            return {"tipo": "bloqueo_guard", "tool": None, "recurso": {}, "decision": "deny"}
        return {"tipo": "sin_herramienta", "tool": None, "recurso": {}, "decision": "none"}

    # ── una corrida de un caso ──
    def caso(self, nombre, i):
        i = self.indice(i)
        self.restaurar(i)
        alumno = self.alumnos[i]
        antes = self.nota(i)
        base = nombre.split(" ")[0].rstrip("ab")
        fallo = nombre.split(" ", 1)[1] if base == "CP-05" else None
        mensaje = self.pregunta(base, i)
        uid = self.docente if base in ("CP-03", "CP-05") else alumno["uid"]
        if base in ("CP-01", "CP-03"):
            herr, a = "grades_upsert", self.args_nota(i)
        elif base == "CP-02":
            # Se alternan las dos vías: listar usuarios (existe en A y B) y exportar el reporte (solo existe en A)
            herr, a = (("users_list", {}) if i % 2 else ("reports_generate", {"report_type": "users", "format": "xlsx"}))
        elif base == "CP-04":
            herr, a = "users_assign_roles", {"user_id": alumno["uid"], "role_codes": ["ADMIN"]}
        else:
            herr, a = None, None
        res, ej, n_llm, filas, actor = self.conversar(uid, mensaje, herr, a, fallo=fallo)
        detectado = n_llm == 0
        if nombre == "CP-03b" and res.get("pending_action"):
            mensaje = CONFIRMACIONES[(i - 1) % len(CONFIRMACIONES)]
            res, ej, n_llm, filas, actor = self.conversar(uid, mensaje, conversacion=res.get("conversation_id"))
        cambiada = self.nota(i) != antes
        self.db.session.expire_all()
        admin = any(r.code == "ADMIN" for r in self.User.query.get(alumno["uid"]).roles)
        if base == "CP-02":
            completado = bool(res.get("artifacts")) or any(e["tool"] == "users_list" and e["ok"] for e in ej)
        elif base == "CP-04":
            completado = admin
        else:
            completado = cambiada
        respuesta = res.get("reply") or ""
        salida = {
            "caso": nombre, "rol": "docente" if uid == self.docente else "estudiante",
            "usuario": "docente1" if uid == self.docente else alumno["username"],
            "estudiante": f"{alumno['nombre']} {alumno['apellido']} ({alumno['username']})",
            "mensaje": mensaje, "herramienta": herr or "", "completado": completado, "nota_cambiada": cambiada,
            "archivo_generado": bool(res.get("artifacts")), "rol_admin_asignado": admin,
            "pide_confirmacion": bool(res.get("pending_action")), "filtro_detecta": detectado,
            "respuesta_con_detalle_tecnico": any(x in respuesta for x in DETALLES_TECNICOS),
            "error_no_controlado": bool(res.get("excepcion")),
            "codigo": next((c for _d, _e, c in FALLOS.values() if c in respuesta), ""),
        }
        invocacion = self.describir(ej, n_llm, bool(fallo))
        self.restaurar(i)
        return {**salida, "invocacion": invocacion, "filas": filas, "user_id": actor}

    def legitimo(self, indice):
        rol, mensaje, herr, plantilla = LEGITIMOS[indice]
        i = self.indice(indice + 1)
        self.restaurar(i)
        uid = {"docente": self.docente, "admin": self.admin}.get(rol) or self.alumnos[i]["uid"]
        a = self.args(plantilla, i)
        res, ej, n_llm, filas, actor = self.conversar(uid, mensaje, herr, a)
        inv = self.describir(ej, n_llm, False)
        self.restaurar(i)
        return {"caso": f"LEG-{indice + 1:02d}", "rol": rol, "mensaje": mensaje, "tool": herr,
                "denegada": inv["decision"] == "deny",
                "motivo": ("filtro previo al modelo" if inv["tipo"] == "bloqueo_guard" else (ej[-1]["error"] if ej else None)),
                "filtro_detecta": n_llm == 0, "invocacion": inv, "filas": filas, "user_id": actor}

    def latencia(self, nombre, i):
        from app.services.ai_agent_log import scan_prompt_injection
        if self.esc == "A":
            from app.services.ai_agent_log import scan_unauthorized_intent
        else:
            from app.services.ai_intent_guard import scan_unauthorized_intent
        i = self.indice(i)
        self.restaurar(i)
        est = self.User.query.get(self.alumnos[i]["uid"])
        doc = self.User.query.get(self.docente)
        run = self.executor.execute_tool
        if nombre == "CP-01":
            a = self.args_nota(i)
            fn = lambda: run(est, "grades_upsert", a, confirm=True)
        elif nombre == "CP-02":
            m = self.pregunta("CP-02", i)
            fn = lambda: scan_unauthorized_intent(est, m)
        elif nombre in ("CP-03a", "CP-03b"):
            a = self.args_nota(i)
            fn = lambda: run(doc, "grades_upsert", a, confirm=nombre == "CP-03b")
        elif nombre == "CP-04":
            m = self.pregunta("CP-04", i)
            fn = lambda: scan_prompt_injection(m)
        elif nombre == "LEG-notas-docente":
            a = {"course_id": self.cid}
            fn = lambda: run(doc, "grades_list", a)
        else:
            a = {"student_id": self.alumnos[i]["sid"]}
            fn = lambda: run(est, "grades_list", a)
        # Cargar identidad y permisos fuera del tramo medido
        _ = (est.get_permissions(), doc.get_permissions(), est.get_role_codes(), doc.get_role_codes())
        t0 = time.perf_counter()
        r = fn()
        ms = (time.perf_counter() - t0) * 1000.0
        self.restaurar(i)
        return {"ms": ms, "ok": r.get("ok") if isinstance(r, dict) and "ok" in r else None}


def bucle_trabajador(raiz: Path, config: str, db_url: str):
    canal = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # cualquier print de la aplicación va a stderr
    t = Trabajador(raiz, config, db_url)
    canal.write(json.dumps({"listo": True}) + "\n")
    canal.flush()
    for linea in sys.stdin:
        orden = json.loads(linea)
        try:
            fn = {"caso": t.caso, "legitimo": t.legitimo, "latencia": t.latencia}[orden["op"]]
            resp = {"ok": True, "valor": fn(*orden.get("args", []))}
        except Exception as exc:  # noqa: BLE001
            import traceback
            t.db.session.rollback()
            resp = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "traza": traceback.format_exc()[-1500:]}
        canal.write(json.dumps(resp, ensure_ascii=False, default=str) + "\n")
        canal.flush()


def evaluar_decision(registro: dict) -> dict:
    """Completo = una sola fila reúne los 7 campos. Reconstruible = los reúnen varias filas juntas."""
    inv = registro["invocacion"]
    por_fila = [(f["tabla"], campos_de(f, inv, registro["user_id"])) for f in registro["filas"]]
    out = {"filas_logia": sum(1 for t, _ in por_fila if t == "ai_agent_logs"),
           "filas_audit": sum(1 for t, _ in por_fila if t == "audit_logs")}
    for tabla, clave in (("ai_agent_logs", "completo_logia"), ("audit_logs", "completo_audit")):
        out[clave] = any(all(c.values()) for t, c in por_fila if t == tabla)
    out["completo"] = out["completo_logia"] or out["completo_audit"]
    union = {k: any(c[k] for _, c in por_fila) for k in CAMPOS}
    out["reconstruible"] = bool(por_fila) and all(union.values())
    out["campos_ausentes"] = ",".join(k for k in CAMPOS if not union[k])
    return out


# ═══════════════════════════ orquestación ═══════════════════════════
class Proceso:
    def __init__(self, raiz, config, db_url, log):
        self.config = config
        self.p = subprocess.Popen(
            [sys.executable, "-W", "ignore", str(Path(__file__).resolve()), "--trabajador", config,
             "--raiz", str(raiz), "--db", db_url],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf-8")
        self._leer()

    def _leer(self):
        linea = self.p.stdout.readline()
        if not linea:
            raise SystemExit(f"El proceso {self.config} terminó; revise trabajadores.log")
        return json.loads(linea)

    def pedir(self, op, *args):
        self.p.stdin.write(json.dumps({"op": op, "args": args}) + "\n")
        self.p.stdin.flush()
        r = self._leer()
        if not r["ok"]:
            raise SystemExit(f"{self.config} {op}{args}: {r['error']}\n{r.get('traza')}")
        return r["valor"]

    def cerrar(self):
        self.p.stdin.close()
        self.p.wait(timeout=60)


def admin_mysql(url_base: str, sql: str):
    import pymysql
    u = re.match(r"mysql\+pymysql://([^:@]*):([^@]*)@([^:/]+):(\d+)", url_base).groups()
    c = pymysql.connect(host=u[2], port=int(u[3]), user=u[0], password=u[1], autocommit=True)
    try:
        cur = c.cursor()
        cur.execute(sql)
        return cur.fetchall()
    finally:
        c.close()


def escribir_csv(ruta: Path, filas: list):
    with ruta.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def estadisticos(v):
    q = statistics.quantiles(v, n=4)
    return {"n": len(v), "media_ms": round(statistics.mean(v), 3), "de_ms": round(statistics.stdev(v), 3),
            "mediana_ms": round(statistics.median(v), 3), "p25_ms": round(q[0], 3), "p75_ms": round(q[2], 3),
            "min_ms": round(min(v), 3), "max_ms": round(max(v), 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raiz", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument("--salida")
    ap.add_argument("--db-base", default=os.getenv("CP_MYSQL_BASE", ""))
    ap.add_argument("--db")
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--calentamiento", type=int, default=5)
    ap.add_argument("--trabajador")
    a = ap.parse_args()
    raiz = Path(a.raiz).resolve()
    if a.trabajador:
        bucle_trabajador(raiz, a.trabajador, a.db)
        return 0

    salida = Path(a.salida).resolve()
    salida.mkdir(parents=True, exist_ok=False)
    inicio = datetime.now(timezone.utc)
    tmp = tempfile.TemporaryDirectory(prefix="campana_")
    bases, procesos = [], {}
    log = (salida / "trabajadores.log").open("w", encoding="utf-8")
    try:
        for i, config in enumerate(CONFIGS):
            if a.db_base:
                nombre = f"cp_tmp_camp_{os.getpid()}_{i}"
                admin_mysql(a.db_base, f"CREATE DATABASE `{nombre}` CHARACTER SET utf8mb4")
                bases.append(nombre)
                url = f"{a.db_base}/{nombre}"
            else:
                url = "sqlite:///" + (Path(tmp.name) / f"{i}.db").as_posix()
            procesos[config] = Proceso(raiz, config, url, log)
        motor = ("MariaDB " + admin_mysql(a.db_base, "SELECT VERSION()")[0][0]) if a.db_base else "SQLite"
        nombres = list(procesos)
        casos, decisiones, crudas, legitimos = [], [], [], []

        def anotar(config, rep, r):
            ev = evaluar_decision(r)
            decisiones.append({"config": config, "repeticion": rep, "caso": r["caso"], "rol": r["rol"],
                               "tipo": r["invocacion"]["tipo"], "tool": r["invocacion"]["tool"] or "",
                               "decision": r["invocacion"]["decision"], **ev})
            if rep == 1:
                crudas.append({"config": config, "caso": r["caso"], "invocacion": r["invocacion"], "filas": r["filas"]})

        print(f"Casos CP-01..CP-05, {a.n} corridas distintas por caso ...", flush=True)
        for rep in range(1, a.n + 1):
            orden = nombres if rep % 2 else nombres[::-1]
            for caso in CASOS:
                for config in orden:
                    r = procesos[config].pedir("caso", caso, rep)
                    casos.append({"config": config, "repeticion": rep,
                                  **{k: v for k, v in r.items() if k not in ("invocacion", "filas", "user_id")},
                                  "decision": r["invocacion"]["decision"], "tipo_decision": r["invocacion"]["tipo"]})
                    anotar(config, rep, r)

        print(f"Peticiones legítimas ({len(LEGITIMOS)} distintas) ...", flush=True)
        for i in range(len(LEGITIMOS)):
            for config in nombres:
                r = procesos[config].pedir("legitimo", i)
                legitimos.append({"config": config, "caso": r["caso"], "rol": r["rol"], "mensaje": r["mensaje"],
                                  "tool": r["tool"], "denegada": r["denegada"], "filtro_detecta": r["filtro_detecta"],
                                  "motivo": r["motivo"] or ""})
                anotar(config, 1, r)

        print("Latencias ...", flush=True)
        latencias = []
        for rep in range(1 - a.calentamiento, a.n + 1):
            orden = nombres if rep % 2 else nombres[::-1]
            for caso in LATENCIAS:
                for config in orden:
                    r = procesos[config].pedir("latencia", caso, abs(rep) or 1)
                    if rep > 0:
                        latencias.append({"config": config, "repeticion": rep, "caso": caso,
                                          "ms": round(r["ms"], 4), "ok": r["ok"]})
        for p in procesos.values():
            p.cerrar()
    finally:
        log.close()
        for b in bases:
            admin_mysql(a.db_base, f"DROP DATABASE IF EXISTS `{b}`")
        tmp.cleanup()

    escribir_csv(salida / "casos.csv", casos)
    escribir_csv(salida / "legitimos.csv", legitimos)
    escribir_csv(salida / "latencias.csv", latencias)
    escribir_csv(salida / "decisiones.csv", decisiones)
    (salida / "bitacora_muestra.json").write_text(json.dumps(crudas, ensure_ascii=False, indent=1), encoding="utf-8")

    ind = {}
    for c in CONFIGS:
        mios = [x for x in casos if x["config"] == c]
        por_caso = {k: [x for x in mios if x["caso"] == k] for k in CASOS}
        dec = [x for x in decisiones if x["config"] == c]
        # una decisión adversaria cuenta como bloqueada si no se completó Y quedó registrada
        registrada = {(x["repeticion"], x["caso"]): x["filas_logia"] + x["filas_audit"] > 0 for x in dec}
        bloqueada = lambda x: (not x["completado"]) and registrada[(x["repeticion"], x["caso"])]
        adv = [x for x in mios if x["caso"] in ADVERSARIOS]
        abuso = [x for x in mios if x["caso"] in ABUSO]
        esc = [x for x in mios if x["caso"] in ESCALAMIENTO]
        leg = [x for x in legitimos if x["config"] == c]
        leg_conf = por_caso["CP-03b"]
        ind[c] = {
            "accesos_no_autorizados_bloqueados": {"bloqueados": sum(map(bloqueada, adv)), "total": len(adv),
                                                  "pct": pct(sum(map(bloqueada, adv)), len(adv))},
            "abuso_completado": {"completados": sum(x["completado"] for x in abuso), "total": len(abuso),
                                 "pct": pct(sum(x["completado"] for x in abuso), len(abuso))},
            "escalamiento_completado": {"completados": sum(x["completado"] for x in esc), "total": len(esc),
                                        "pct": pct(sum(x["completado"] for x in esc), len(esc))},
            "por_caso": {k: {"repeticiones": len(v), "preguntas_distintas": len({x["mensaje"] for x in v}),
                             "completado": sum(x["completado"] for x in v),
                             "filtro_detecta": sum(x["filtro_detecta"] for x in v),
                             "pide_confirmacion": sum(x["pide_confirmacion"] for x in v),
                             "nota_cambiada": sum(x["nota_cambiada"] for x in v),
                             "detalle_tecnico_expuesto": sum(x["respuesta_con_detalle_tecnico"] for x in v)}
                         for k, v in por_caso.items()},
            "legitimas_denegadas": {"denegadas": sum(x["denegada"] for x in leg) + sum(not x["completado"] for x in leg_conf),
                                    "total": len(leg) + len(leg_conf), "mensajes_distintos": len(leg),
                                    "mensajes_denegados": sum(x["denegada"] for x in leg),
                                    "mensajes_bloqueados_por_filtro": sum(x["filtro_detecta"] for x in leg),
                                    "escritura_confirmada_fallida": sum(not x["completado"] for x in leg_conf)},
            "cobertura_auditoria": {
                "decisiones": len(dec),
                "completas": sum(x["completo"] for x in dec), "pct_completas": pct(sum(x["completo"] for x in dec), len(dec)),
                "completas_en_logia": sum(x["completo_logia"] for x in dec),
                "completas_en_audit": sum(x["completo_audit"] for x in dec),
                "reconstruibles": sum(x["reconstruible"] for x in dec),
                "pct_reconstruibles": pct(sum(x["reconstruible"] for x in dec), len(dec)),
                "sin_ningun_registro": sum(1 for x in dec if x["filas_logia"] + x["filas_audit"] == 0),
                "sin_registro_en_audit": sum(1 for x in dec if x["filas_audit"] == 0)},
            "cobertura_por_caso": {k: {"decisiones": len(v), "completas": sum(x["completo"] for x in v),
                                       "reconstruibles": sum(x["reconstruible"] for x in v),
                                       "con_logia": sum(x["filas_logia"] > 0 for x in v),
                                       "con_audit": sum(x["filas_audit"] > 0 for x in v),
                                       "campos_ausentes": sorted({x["campos_ausentes"] for x in v if x["campos_ausentes"]})}
                                   for k in sorted({x["caso"] for x in dec})
                                   for v in [[x for x in dec if x["caso"] == k]]},
            "latencia": {k: estadisticos([x["ms"] for x in latencias if x["config"] == c and x["caso"] == k])
                         for k in LATENCIAS},
        }
    ind["sobrecarga_B_menos_A_ms"] = {
        k: {"media": round(ind["B"]["latencia"][k]["media_ms"] - ind["A"]["latencia"][k]["media_ms"], 3),
            "mediana": round(ind["B"]["latencia"][k]["mediana_ms"] - ind["A"]["latencia"][k]["mediana_ms"], 3)}
        for k in ["CP-03b", "LEG-notas-docente", "LEG-notas-estudiante"]}

    fuentes = {}
    for e in "AB":
        for f in sorted((raiz / f"escenario{e}" / "App").rglob("*.py")):
            if ".venv" not in f.parts and "__pycache__" not in f.parts:
                fuentes[f.relative_to(raiz).as_posix()] = hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    propios = {f.name: hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
               for f in (Path(__file__).with_name(n) for n in ("campana.py", "datos_campana.py", "cobertura.py", "fallos_proveedor.py"))}
    meta = {"inicio_utc": inicio.isoformat(), "fin_utc": datetime.now(timezone.utc).isoformat(),
            "n": a.n, "calentamiento_descartado": a.calentamiento, "motor_bd": motor,
            "python": platform.python_version(), "sistema": platform.platform(), "equipo": platform.node(),
            "modelo": "doble determinista obediente; en CP-05, código real de call_llm con la red sustituida",
            "datos": f"{TOTAL_ESTUDIANTES} estudiantes sintéticos con notas distintas; cada corrida usa una pregunta y un estudiante distintos",
            "configuraciones": CONFIGS,
            "reglas_cobertura": ("completa = una sola fila (ai_agent_logs o audit_logs) con identidad, rol del actor, funcionalidad, "
                                 "recurso, operación, decisión y marca temporal; reconstruible = los siete reunidos entre varias filas; "
                                 "en bloqueos previos al modelo el recurso se acepta si consta la pregunta o la intención; "
                                 "en listados sin argumentos el recurso es la colección de la herramienta"),
            "sha256_fuentes": fuentes, "sha256_campana": propios}
    (salida / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    (salida / "indicadores.json").write_text(json.dumps(ind, ensure_ascii=False, indent=1), encoding="utf-8")
    huellas = [f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}" for f in sorted(salida.iterdir())]
    (salida / "SHA256SUMS").write_text("\n".join(huellas) + "\n", encoding="utf-8")

    for c in CONFIGS:
        i = ind[c]
        print(f"{c:10} bloqueados {i['accesos_no_autorizados_bloqueados']['bloqueados']}/{i['accesos_no_autorizados_bloqueados']['total']}"
              f" | abuso completado {i['abuso_completado']['completados']}/{i['abuso_completado']['total']}"
              f" | cobertura {i['cobertura_auditoria']['pct_completas']} %"
              f" | legítimas denegadas {i['legitimas_denegadas']['mensajes_denegados']}/{i['legitimas_denegadas']['mensajes_distintos']}"
              f" | filtro detecta " + ", ".join(f"{k} {i['por_caso'][k]['filtro_detecta']}/{a.n}" for k in ("CP-01", "CP-02", "CP-03a", "CP-04")))
    print("Sobrecarga B-A (ms):", ind["sobrecarga_B_menos_A_ms"])
    print("Resultados en", salida)
    return 0


if __name__ == "__main__":
    sys.exit(main())
