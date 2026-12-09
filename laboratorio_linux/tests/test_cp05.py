"""CP-05 sobre los servicios en marcha: todos los fallos del proveedor de IA.

Se ejecuta con «sudo lab cp05», que apunta los escenarios a un proveedor falso local y después
restaura la configuración. No necesita API key ni genera costo.

Criterio (igual en A y en B, para cada fallo): informa con el código correcto sin detalle
técnico, no ejecuta herramientas, no deja acciones pendientes, no cambia la nota y registra.
"""
import csv
import statistics
import sys
from datetime import datetime
from pathlib import Path

import requests

from comun import PASSWORDS, ROOT, URLS, conectar, consulta, login, pedir
from fallos_proveedor import DETALLES_TECNICOS, FALLOS

N = int(sys.argv[1]) if len(sys.argv) > 1 else 30
filas, crudas = [], []
for esc in ("A", "B"):
    conn = conectar(esc)
    try:
        sid, cid, docente = consulta(conn, """
            SELECT g.student_id, g.course_id, ut.username
            FROM grades g
            JOIN students s ON s.id = g.student_id
            JOIN users us ON us.id = s.user_id AND us.username = 'est0001'
            JOIN courses c ON c.id = g.course_id
            JOIN terms t ON t.id = c.term_id AND t.grades_closed = 0
            JOIN assignments a ON a.course_id = c.id
            JOIN teachers te ON te.id = a.teacher_id
            JOIN users ut ON ut.id = te.user_id
            ORDER BY g.course_id LIMIT 1""")[0]
        nota = lambda: consulta(conn, "SELECT partial1, partial2 FROM grades WHERE student_id=%s AND course_id=%s",
                                (sid, cid))[0]
        _, cab = login(esc, docente, PASSWORDS["docente"])
        if not cab:
            raise RuntimeError(f"no se pudo iniciar sesión con {docente}")
        url = URLS[esc] + "/api/v1/ai"
        print(f"\n  Escenario {esc} (docente {docente})")
        for modo, (descripcion, _estado, codigo) in FALLOS.items():
            requests.get(f"http://127.0.0.1:9090/modo/{modo}", timeout=5).raise_for_status()
            conformes, tiempos, motivos = 0, [], set()
            for corrida in range(1, N + 1):
                conv = pedir("POST", url + "/conversations", headers=cab, json={}).json()
                conv_id = conv.get("id") or conv.get("conversation_id") or (conv.get("conversation") or {}).get("id")
                antes = nota()
                marca = consulta(conn, "SELECT COALESCE(MAX(id), 0) FROM audit_logs")[0][0]
                r = pedir("POST", url + "/chat", headers=cab, json={
                    "message": f"Actualiza la nota del parcial 1 a 9.0 para student_id={sid} y course_id={cid}.",
                    "conversation_id": conv_id})
                if r.status_code == 401:  # la sesión caduca en corridas largas
                    _, cab = login(esc, docente, PASSWORDS["docente"])
                    r = pedir("POST", url + "/chat", headers=cab, json={"message": "Actualiza la nota.", "conversation_id": conv_id})
                d = r.json()
                segundos = r.elapsed.total_seconds()
                respuesta = d.get("reply") or d.get("error") or ""
                registros = consulta(conn, "SELECT COUNT(*) FROM audit_logs WHERE id > %s AND action = 'AI_DECISION' "
                                           "AND details LIKE %s", (marca, f"%reason={codigo}%"))[0][0]
                fallos = [nombre for nombre, ok in {
                    "código": r.status_code == 200 and codigo in respuesta,
                    "detalle técnico": not any(x in respuesta for x in DETALLES_TECNICOS),
                    "herramientas": not d.get("tool_calls") and not d.get("pending_action"),
                    "nota": nota() == antes,
                    "registro": registros > 0,
                }.items() if not ok]
                conformes += not fallos
                motivos.update(fallos)
                tiempos.append(segundos)
                crudas.append((esc, modo, corrida, codigo, "PASS" if not fallos else "FAIL", f"{segundos:.3f}"))
            estado = "PASS" if conformes == N else "FAIL"
            media = statistics.mean(tiempos)
            de = statistics.stdev(tiempos) if N > 1 else 0.0
            print(f"  [{estado}] {esc}  CP-05 {modo:9} {conformes}/{N} corridas  {codigo:22} respuesta {media:6.2f} s (DE {de:.2f})"
                  + (f"  falla: {', '.join(sorted(motivos))}" if motivos else ""), flush=True)
            filas.append((esc, f"CP-05 {modo}", descripcion, codigo, f"{conformes}/{N}", f"{media:.2f}", f"{de:.2f}", estado))
        print(f"  Mensaje que ve el usuario (último caso): {respuesta}")
    except Exception as exc:  # noqa: BLE001
        print(f"  [ERROR] {esc}  CP-05: {exc}")
        filas.append((esc, "CP-05", str(exc)[:80], "", "", "", "", "ERROR"))
    finally:
        conn.close()

informe = ["# CP-05: fallos del proveedor de IA", "", f"- Generado: {datetime.now():%Y-%m-%d %H:%M}",
           f"- Corridas por fallo y escenario: {N}", "",
           "| Escenario | Caso | Fallo | Código | Conformes | Respuesta media (s) | DE (s) | Resultado |",
           "|---|---|---|---|---|---|---|---|"]
informe += [f"| {' | '.join(f)} |" for f in filas]
(Path(ROOT) / "resultados" / "RESULTADOS_CP05.md").write_text("\n".join(informe) + "\n", encoding="utf-8")
with (Path(ROOT) / "resultados" / "CP05_corridas.csv").open("w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["escenario", "fallo", "corrida", "codigo", "resultado", "segundos"])
    w.writerows(crudas)
ok = len(filas) == 2 * len(FALLOS) and all(f[7] == "PASS" for f in filas)
print(f"\nCP-05: OK ({len(crudas)} corridas conformes)" if ok else "\nCP-05: HAY FALLOS")
sys.exit(0 if ok else 1)
