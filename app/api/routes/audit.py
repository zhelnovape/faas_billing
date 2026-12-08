from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.time import UtcDatetime
from app.models import AuditLog
from app.schemas.audit import AuditLogRead

router = APIRouter(prefix="/audit-log", tags=["audit"])


@router.get("", response_model=list[AuditLogRead])
def list_audit_log(
    action: str | None = None,
    entity_type: str | None = None,
    entity_id: int | None = None,
    actor: str | None = None,
    date_from: UtcDatetime | None = None,
    date_to: UtcDatetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = select(AuditLog).order_by(AuditLog.ts.desc(), AuditLog.id.desc())
    if action is not None:
        query = query.where(AuditLog.action == action)
    if entity_type is not None:
        query = query.where(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        query = query.where(AuditLog.entity_id == entity_id)
    if actor is not None:
        query = query.where(AuditLog.actor == actor)
    if date_from is not None:
        query = query.where(AuditLog.ts >= date_from)
    if date_to is not None:
        query = query.where(AuditLog.ts < date_to)
    return db.scalars(query.limit(limit).offset(offset)).all()
