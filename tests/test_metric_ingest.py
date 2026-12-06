from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.time import EPOCH
from app.models import Client, FaasFunction, Metric, Tariff, TariffVersion
from app.schemas.metric import MetricCreate
from app.services.metric_ingest import (
    IngestStatus,
    TariffVersionNotFound,
    ingest_batch,
    ingest_metric,
)


def make_function(db, name="client"):
    client = Client(name=name)
    tariff = Tariff(name="tariff")
    db.add_all([client, tariff])
    db.flush()
    db.add(
        TariffVersion(
            tariff_id=tariff.id,
            version_number=1,
            valid_from=EPOCH,
            params_hash="0" * 64,
        )
    )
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


def test_metric_gets_tariff_version(sqlite_session):
    function = make_function(sqlite_session)
    version = sqlite_session.scalar(select(TariffVersion))

    result = ingest_metric(sqlite_session, function, make_data(function))

    assert result.metric.tariff_version_id == version.id


def test_tariff_without_version_is_not_accepted(sqlite_session):
    function = make_function(sqlite_session)
    sqlite_session.query(TariffVersion).delete()

    with pytest.raises(TariffVersionNotFound):
        ingest_metric(sqlite_session, function, make_data(function))


def add_version(db, function, number, valid_from):
    version = TariffVersion(
        tariff_id=function.tariff_id,
        version_number=number,
        valid_from=valid_from,
        params_hash="0" * 64,
    )
    db.add(version)
    db.commit()
    return version


def version_of(db, function, event_id, occurred_at):
    data = make_data(function, event_id, occurred_at=occurred_at)
    return ingest_metric(db, function, data).metric.tariff_version_id


def test_version_is_chosen_by_event_time(sqlite_session):
    function = make_function(sqlite_session)
    first = sqlite_session.scalar(select(TariffVersion))
    second = add_version(sqlite_session, function, 2, datetime(2026, 11, 10, tzinfo=UTC))

    before = version_of(sqlite_session, function, "e1", datetime(2026, 11, 9, 23, 59, tzinfo=UTC))
    boundary = version_of(sqlite_session, function, "e2", datetime(2026, 11, 10, tzinfo=UTC))
    after = version_of(sqlite_session, function, "e3", datetime(2026, 11, 20, tzinfo=UTC))

    assert before == first.id
    assert boundary == second.id
    assert after == second.id


def test_late_event_keeps_old_version(sqlite_session):
    function = make_function(sqlite_session)
    first = sqlite_session.scalar(select(TariffVersion))
    add_version(sqlite_session, function, 2, datetime(2026, 11, 10, tzinfo=UTC))

    late = version_of(sqlite_session, function, "late", datetime(2026, 11, 1, tzinfo=UTC))

    assert late == first.id


def test_repeat_after_new_version_keeps_version(sqlite_session):
    function = make_function(sqlite_session)
    first = sqlite_session.scalar(select(TariffVersion))
    moment = datetime(2026, 11, 20, tzinfo=UTC)
    original = version_of(sqlite_session, function, "e1", moment)
    sqlite_session.commit()
    add_version(sqlite_session, function, 2, datetime(2026, 11, 10, tzinfo=UTC))

    repeat = ingest_metric(sqlite_session, function, make_data(function, "e1", occurred_at=moment))

    assert original == first.id
    assert repeat.status == IngestStatus.DUPLICATE
    assert repeat.metric.tariff_version_id == first.id


def test_event_before_first_version_uses_first_version(sqlite_session):
    function = make_function(sqlite_session)
    first = sqlite_session.scalar(select(TariffVersion))
    first_id = first.id
    sqlite_session.query(TariffVersion).update({"valid_from": datetime(2100, 1, 1, tzinfo=UTC)})
    sqlite_session.commit()

    result = version_of(sqlite_session, function, "e1", datetime(2026, 11, 1, tzinfo=UTC))

    assert result == first_id


def test_batch_inserts_new_and_skips_existing(sqlite_session):
    function = make_function(sqlite_session)
    ingest_metric(sqlite_session, function, make_data(function, "e1"))
    events = [
        make_data(function, "e1"),
        make_data(function, "e2"),
        make_data(function, "e3", duration_ms=5),
    ]

    statuses = ingest_batch(sqlite_session, {function.id: function}, events)
    sqlite_session.commit()

    assert statuses == [IngestStatus.DUPLICATE, IngestStatus.ACCEPTED, IngestStatus.ACCEPTED]
    assert count_metrics(sqlite_session) == 3


def test_batch_conflict_keeps_stored_data(sqlite_session):
    function = make_function(sqlite_session)
    ingest_metric(sqlite_session, function, make_data(function, "e1"))

    statuses = ingest_batch(
        sqlite_session, {function.id: function}, [make_data(function, "e1", duration_ms=5)]
    )
    sqlite_session.commit()

    assert statuses == [IngestStatus.CONFLICT]
    assert sqlite_session.scalar(select(Metric.duration_ms)) == 1000


def test_batch_without_tariff_version_is_refused(sqlite_session):
    function = make_function(sqlite_session)
    sqlite_session.query(TariffVersion).delete()

    with pytest.raises(TariffVersionNotFound):
        ingest_batch(sqlite_session, {function.id: function}, [make_data(function)])


def test_batch_survives_event_saved_by_parallel_request(sqlite_session, monkeypatch):
    function = make_function(sqlite_session)
    ingest_metric(sqlite_session, function, make_data(function, "e1"))
    monkeypatch.setattr("app.services.metric_ingest.find_existing", lambda db, keys: {})

    statuses = ingest_batch(
        sqlite_session,
        {function.id: function},
        [make_data(function, "e1"), make_data(function, "e2")],
    )
    sqlite_session.commit()

    assert statuses == [IngestStatus.DUPLICATE, IngestStatus.ACCEPTED]
    assert count_metrics(sqlite_session) == 2
