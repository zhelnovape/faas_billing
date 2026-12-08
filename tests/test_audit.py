from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select, update

from app.core.database import get_db
from app.main import app
from app.models import AuditLog, Client, Metric, TariffVersion
from app.services.audit import record_audit
from app.services.metric_ingest import IngestStatus, ingest_metric
from tests.test_api import make_event
from tests.test_metric_ingest import make_data, make_function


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


def conflicts(db_rows):
    return [r for r in db_rows(AuditLog) if r.action == "EVENT_CONFLICT"]


def test_event_conflict_is_audited(client, function_id, db_rows):
    client.post("/api/v1/metrics", json=make_event(function_id))

    response = client.post("/api/v1/metrics", json=make_event(function_id, duration_ms=2000))

    assert response.status_code == 409
    records = conflicts(db_rows)
    assert len(records) == 1
    assert records[0].entity_type == "metric"
    assert records[0].entity_id == db_rows(Metric)[0].id
    assert records[0].details["event_id"] == "event-1"
    assert records[0].details["stored_hash"] != records[0].details["received_hash"]


def test_duplicate_and_accepted_events_are_not_audited(client, function_id, db_rows):
    client.post("/api/v1/metrics", json=make_event(function_id))
    client.post("/api/v1/metrics", json=make_event(function_id))

    assert conflicts(db_rows) == []


def test_conflict_record_is_rolled_back_with_transaction(sqlite_session):
    function = make_function(sqlite_session)
    ingest_metric(sqlite_session, function, make_data(function))
    sqlite_session.commit()

    result = ingest_metric(sqlite_session, function, make_data(function, duration_ms=2000))
    sqlite_session.rollback()

    assert result.status == IngestStatus.CONFLICT
    assert sqlite_session.scalar(select(AuditLog)) is None


def test_hash_mismatch_is_audited(client, function_id, db_rows):
    client.post("/api/v1/metrics", json=make_event(function_id))
    db = next(app.dependency_overrides[get_db]())
    db.execute(update(TariffVersion).values(price_per_ms=Decimal("0.5")))
    db.commit()
    db.close()

    response = client.get(f"/api/v1/billing/functions/{function_id}/cost")

    assert response.status_code == 500
    records = [r for r in db_rows(AuditLog) if r.action == "HASH_MISMATCH"]
    assert len(records) == 1
    assert records[0].entity_id == db_rows(TariffVersion)[0].id
    assert records[0].details["function_id"] == function_id
