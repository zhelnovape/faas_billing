from sqlalchemy.orm import Session

from app.models import AuditLog

SYSTEM_ACTOR = "system"


def record_audit(
    db: Session,
    action: str,
    entity_type: str,
    entity_id: int | None = None,
    details: dict | None = None,
    actor: str = SYSTEM_ACTOR,
    request_id: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
        request_id=request_id,
    )
    db.add(entry)
    return entry
