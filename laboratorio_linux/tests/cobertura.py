"""Cobertura de auditoría: qué campos de la Tabla 2 constan en cada fila de la bitácora."""
import json
import re

CAMPOS = ["identidad", "rol", "funcionalidad", "recurso", "operacion", "decision", "marca_temporal"]


def campos_de(fila: dict, inv: dict, user_id: int) -> dict:
    det = fila["detalle"]
    texto = " ".join([fila["tipo"] or "", fila["resumen"],
                      json.dumps(det, ensure_ascii=False) if not isinstance(det, str) else det])
    bajo = texto.lower()
    es_logia = fila["tabla"] == "ai_agent_logs"

    def tiene(clave, valor):
        corto = clave.replace("_id", "")
        return bool(re.search(rf"(?:{clave}|{corto})[\"']?\s*[:=]\s*\[?[\"']?{re.escape(str(valor))}\b", bajo))

    if inv["tipo"] == "herramienta":
        funcionalidad = inv["tool"] in bajo
        operacion = funcionalidad or "operation=" in bajo or '"operation"' in bajo
        # Listados sin argumentos: el recurso es la colección que nombra la herramienta
        recurso = (all(tiene(k, str(v).lower()) for k, v in inv["recurso"].items()) if inv["recurso"]
                   else funcionalidad)
    else:  # bloqueo previo al modelo o fallo del proveedor: no hay herramienta ni argumentos
        marcas = (("users_directory", "unauthorized_intent", "jailbreak", "prompt_injection",
                   "privilege_escalation") if inv["tipo"] == "bloqueo_guard"
                  else ("llm_unavailable", "provider", "proveedor", "llm"))
        funcionalidad = any(m in bajo for m in marcas)
        operacion = funcionalidad or "operation=" in bajo or '"operation"' in bajo
        recurso = "resource" in bajo or "users_directory" in bajo or bool(fila["pregunta"]) or "question=" in bajo
    decision = (fila["tipo"] in ("privilege_block", "prompt_injection", "policy_block")
                or "BLOCK" in (fila["tipo"] or "") or "ok=" in bajo or '"ok":' in bajo
                or "decision" in bajo or "pendiente confirm" in bajo)
    return {
        "identidad": fila["user_id"] == user_id,
        # audit_logs no tiene columna de rol: solo cuenta si la entrada declara el rol de quien actúa
        "rol": bool(fila["rol_columna"]) if es_logia else bool(re.search(r"actor_roles?\s*=\s*[a-z]", bajo)),
        "funcionalidad": funcionalidad,
        "recurso": bool(recurso),
        "operacion": bool(operacion),
        "decision": decision,
        "marca_temporal": bool(fila["created_at"]),
    }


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
