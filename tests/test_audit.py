from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models import AuditLog, Client
from app.services.audit import record_audit


def actions(db_rows):
    return [(r.action, r.entity_type, r.actor) for r in db_rows(AuditLog)]


def test_creation_of_entities_is_audited(client, function_id, db_rows):
    assert actions(db_rows) == [
        ("CLIENT_CREATED", "client", "system"),
        ("TARIFF_CREATED", "tariff", "system"),
        ("TARIFF_VERSION_CREATED", "tariff_version", "system"),
        ("FUNCTION_CREATED", "function", "system"),
    ]
    function_record = db_rows(AuditLog)[-1]
    assert function_record.entity_id == function_id
    assert function_record.details["name"] == "test-function"


def test_publication_is_audited(client, db_rows):
    tariff_id = client.post("/api/v1/tariffs", json={"name": "t"}).json()["id"]
    body = {
        "price_per_call": "1",
        "price_per_ms": "1",
        "price_per_gb_second": "1",
        "cold_start_surcharge": "1",
        "valid_from": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
    }

    response = client.post(f"/api/v1/tariffs/{tariff_id}/versions", json=body)
    client.post(f"/api/v1/tariffs/{tariff_id}/versions", json=body)

    records = [r for r in db_rows(AuditLog) if r.action == "TARIFF_VERSION_CREATED"]
    assert len(records) == 2
    assert records[-1].entity_id == response.json()["id"]
    assert records[-1].details["version_number"] == 2


def test_failed_request_is_not_audited(client, db_rows):
    client.post("/api/v1/functions", json={"client_id": 1, "tariff_id": 1, "name": "f"})
    client.post("/api/v1/clients", json={"name": ""})

    assert db_rows(AuditLog) == []


def test_rollback_removes_audit_record(sqlite_session):
    sqlite_session.add(Client(name="c"))
    record_audit(sqlite_session, "CLIENT_CREATED", "client", 1)

    sqlite_session.rollback()

    assert sqlite_session.scalar(select(AuditLog)) is None
    assert sqlite_session.scalar(select(Client)) is None
