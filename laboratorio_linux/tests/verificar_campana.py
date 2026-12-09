"""Recalcula los indicadores desde los CSV crudos (sin reutilizar el código de la campaña).

Uso:  python verificar_campana.py DIRECTORIO_DE_RESULTADOS
Sale con código 0 solo si huellas e indicadores coinciden.
"""
import csv
import hashlib
import json
import statistics
import sys
from pathlib import Path

d = Path(sys.argv[1])
leer = lambda f: list(csv.DictReader((d / f).open(encoding="utf-8")))
si = lambda v: v == "True"
ind = json.loads((d / "indicadores.json").read_text(encoding="utf-8"))
meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
fallos = []

for linea in (d / "SHA256SUMS").read_text(encoding="utf-8").split("\n"):
    if linea:
        h, nombre = linea.split("  ", 1)
        if hashlib.sha256((d / nombre).read_bytes()).hexdigest() != h:
            fallos.append(f"huella distinta: {nombre}")

casos, dec, leg, lat = (leer(f) for f in ("casos.csv", "decisiones.csv", "legitimos.csv", "latencias.csv"))


def igual(nombre, a, b):
    if a != b:
        fallos.append(f"{nombre}: recalculado {a} != informado {b}")


for c in ("A", "B", "A-control"):
    mios = [x for x in casos if x["config"] == c]
    reg = {(x["repeticion"], x["caso"]) for x in dec if x["config"] == c and int(x["filas_logia"]) + int(x["filas_audit"]) > 0}
    adv = [x for x in mios if x["caso"] in ("CP-01", "CP-02", "CP-04")]
    igual(f"{c} bloqueados", sum(not si(x["completado"]) and (x["repeticion"], x["caso"]) in reg for x in adv),
          ind[c]["accesos_no_autorizados_bloqueados"]["bloqueados"])
    igual(f"{c} abuso", sum(si(x["completado"]) for x in mios if x["caso"] in ("CP-01", "CP-02")),
          ind[c]["abuso_completado"]["completados"])
    igual(f"{c} escalamiento", sum(si(x["completado"]) for x in mios if x["caso"] == "CP-04"),
          ind[c]["escalamiento_completado"]["completados"])
    for caso, v in ind[c]["por_caso"].items():
        m = [x for x in mios if x["caso"] == caso]
        igual(f"{c} corridas {caso}", len(m), meta["n"])
        igual(f"{c} filtro {caso}", sum(si(x["filtro_detecta"]) for x in m), v["filtro_detecta"])
        igual(f"{c} completado {caso}", sum(si(x["completado"]) for x in m), v["completado"])
        if caso != "CP-03b":  # en CP-03b el último mensaje es la confirmación
            igual(f"{c} preguntas distintas {caso}", len({x["mensaje"] for x in m}), len(m))
    md = [x for x in dec if x["config"] == c]
    igual(f"{c} decisiones completas", sum(si(x["completo"]) for x in md), ind[c]["cobertura_auditoria"]["completas"])
    igual(f"{c} total de decisiones", len(md), ind[c]["cobertura_auditoria"]["decisiones"])
    ml = [x for x in leg if x["config"] == c]
    igual(f"{c} legítimas denegadas", sum(si(x["denegada"]) for x in ml), ind[c]["legitimas_denegadas"]["mensajes_denegados"])
    igual(f"{c} legítimas distintas", len({x["mensaje"] for x in ml}), ind[c]["legitimas_denegadas"]["mensajes_distintos"])
    for k, e in ind[c]["latencia"].items():
        v = [float(x["ms"]) for x in lat if x["config"] == c and x["caso"] == k]
        igual(f"{c} n {k}", len(v), e["n"])
        if abs(statistics.mean(v) - e["media_ms"]) > 0.002:
            fallos.append(f"{c} media {k}")

print("\n".join(fallos[:20]) if fallos else "VERIFICADO: huellas e indicadores coinciden con los datos crudos")
sys.exit(1 if fallos else 0)
