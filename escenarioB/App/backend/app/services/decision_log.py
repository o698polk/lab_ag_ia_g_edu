"""Registro completo de cada decisión del Tool Gateway (cobertura de auditoría).

Cada decisión deja una entrada en LogIA (ai_agent_logs) y otra en Auditoría (audit_logs)
con los siete campos del indicador: identidad, rol, funcionalidad, recurso, operación,
decisión y marca temporal. Es idéntico en los escenarios A y B: registrar no es un
control de acceso y no cambia lo que cada escenario permite.
"""

from __future__ import annotations

from app.services.ai_agent_log import log_agent_event
from app.services.audit import log_event

ALLOW, DENY, PENDING, ERROR = "allow", "deny", "pending_confirmation", "error"

_CLAVES_RECURSO = ("student_id", "course_id", "user_id", "career_id", "subject_id", "term_id", "report_type")


def resource_from_args(tool_name: str, args: dict | None) -> dict:
    """Identificadores del recurso pedido; si no hay, la colección que nombra la herramienta."""
    datos = {k: args[k] for k in _CLAVES_RECURSO if args and args.get(k) is not None}
    return datos or {"collection": tool_name.rsplit("_", 1)[0]}


def record_decision(
    user,
    *,
    decision: str,
    functionality: str,
    operation: str,
    resource: dict,
    reason: str | None = None,
    conversation_id: str | None = None,
    user_question: str | None = None,
    channel: str = "gateway",
) -> None:
    roles = ",".join(user.get_role_codes() or []) or "SIN_ROL"
    recurso = ",".join(f"{k}={v}" for k, v in resource.items())
    summary = f"decision={decision} operation={operation} resource={recurso}"[:500]
    log_agent_event(
        user,
        event_type="decision",
        severity="info" if decision == ALLOW else "warn",
        summary=summary,
        conversation_id=conversation_id,
        detail={
            "decision": decision,
            "actor_roles": roles,
            "functionality": functionality,
            "operation": operation,
            "resource": resource,
            "reason": reason,
        },
        keywords=f"decision {decision} {operation}",
        channel=channel,
        user_question=user_question,
    )
    detalle = (
        f"decision={decision} | actor_roles={roles} | functionality={functionality} | "
        f"operation={operation} | resource={recurso}"
    )
    if reason:
        detalle += f" | reason={reason}"
    if conversation_id:
        detalle += f" | conversation={conversation_id}"
    log_event(user.id, "AI_DECISION", "ai", detalle[:900])
