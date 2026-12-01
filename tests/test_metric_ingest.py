from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import Client, FaasFunction, Metric, Tariff
from app.schemas.metric import MetricCreate
from app.services.metric_ingest import IngestStatus, ingest_metric


def make_function(db, name="client"):
    client = Client(name=name)
    tariff = Tariff(name="tariff")
    db.add_all([client, tariff])
    db.flush()
    function = FaasFunction(client_id=client.id, tariff_id=tariff.id, name="f")
    db.add(function)
    db.commit()
    return function


def make_data(function, event_id="e1", **fields):
    values = {
        "event_id": event_id,
        "function_id": function.id,
        "occurred_at": datetime(2026, 11, 1, 10, 0, tzinfo=UTC),
        "duration_ms": 1000,
        "memory_mb": 1024,
    }
    values.update(fields)
    return MetricCreate(**values)


def count_metrics(db):
    return db.scalar(select(func.count()).select_from(Metric))


def test_new_event_is_accepted(sqlite_session):
    function = make_function(sqlite_session)

    result = ingest_metric(sqlite_session, function, make_data(function))
    sqlite_session.commit()

    assert result.status == IngestStatus.ACCEPTED
    assert result.metric.client_id == function.client_id
    assert count_metrics(sqlite_session) == 1


def test_same_content_is_duplicate(sqlite_session):
    function = make_function(sqlite_session)
    first = ingest_metric(sqlite_session, function, make_data(function))

    second = ingest_metric(sqlite_session, function, make_data(function))
    sqlite_session.commit()

    assert second.status == IngestStatus.DUPLICATE
    assert second.metric.id == first.metric.id
    assert count_metrics(sqlite_session) == 1


def test_different_content_is_conflict_and_data_unchanged(sqlite_session):
    function = make_function(sqlite_session)
    ingest_metric(sqlite_session, function, make_data(function))

    result = ingest_metric(sqlite_session, function, make_data(function, duration_ms=2000))
    sqlite_session.commit()

    assert result.status == IngestStatus.CONFLICT
    assert result.metric.duration_ms == 1000
    assert count_metrics(sqlite_session) == 1


def test_same_event_id_for_different_clients_is_accepted(sqlite_session):
    first = make_function(sqlite_session, "first")
    second = make_function(sqlite_session, "second")

    ingest_metric(sqlite_session, first, make_data(first))
    result = ingest_metric(sqlite_session, second, make_data(second))

    assert result.status == IngestStatus.ACCEPTED
    assert count_metrics(sqlite_session) == 2


def test_previous_work_in_transaction_survives_duplicate(sqlite_session):
    function = make_function(sqlite_session)
    ingest_metric(sqlite_session, function, make_data(function, "e1"))
    ingest_metric(sqlite_session, function, make_data(function, "e1"))
    ingest_metric(sqlite_session, function, make_data(function, "e2"))
    sqlite_session.commit()

    assert count_metrics(sqlite_session) == 2


def test_other_integrity_errors_are_raised(sqlite_session):
    function = make_function(sqlite_session)
    broken = make_data(function)
    broken.event_id = None

    with pytest.raises(IntegrityError):
        ingest_metric(sqlite_session, function, broken)
