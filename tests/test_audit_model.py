from sqlalchemy import select

from app.models import AuditLog


def test_audit_record_is_saved(sqlite_session):
    sqlite_session.add(
        AuditLog(
            actor="system",
            action="CLIENT_CREATED",
            entity_type="client",
            entity_id=1,
            details={"name": "c"},
        )
    )
    sqlite_session.commit()

    record = sqlite_session.scalar(select(AuditLog))

    assert record.ts is not None
    assert record.details == {"name": "c"}
    assert record.request_id is None
