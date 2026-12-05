from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.database import get_db
from app.main import app
from app.models import FaasFunction, Metric, Tariff, TariffVersion
from app.services.metric_ingest import IngestStatus, ingest_metric
from tests.test_metric_ingest import add_version, make_data, make_function, version_of

pytestmark = pytest.mark.pg


def run_parallel(pg_engine, function_id, datas):
    barrier = Barrier(len(datas))
    factory = sessionmaker(bind=pg_engine)

    def work(data):
        with factory() as db:
            function = db.get(FaasFunction, function_id)
            barrier.wait()
            result = ingest_metric(db, function, data)
            db.commit()
            return result.status

    with ThreadPoolExecutor(len(datas)) as pool:
        return list(pool.map(work, datas))


def test_concurrent_same_events_are_counted_once(pg_engine, pg_session):
    function = make_function(pg_session)
    datas = [make_data(function) for _ in range(8)]

    statuses = run_parallel(pg_engine, function.id, datas)

    assert statuses.count(IngestStatus.ACCEPTED) == 1
    assert statuses.count(IngestStatus.DUPLICATE) == 7
    assert pg_session.scalar(select(func.count()).select_from(Metric)) == 1


def test_concurrent_different_content_gives_one_accepted(pg_engine, pg_session):
    function = make_function(pg_session)
    datas = [make_data(function, duration_ms=1000 + i) for i in range(4)]

    statuses = run_parallel(pg_engine, function.id, datas)

    assert statuses.count(IngestStatus.ACCEPTED) == 1
    assert statuses.count(IngestStatus.CONFLICT) == 3
    assert pg_session.scalar(select(func.count()).select_from(Metric)) == 1


def test_other_database_errors_are_not_turned_into_duplicate(pg_session):
    function = make_function(pg_session)
    foreign = FaasFunction(id=function.id, client_id=999999, tariff_id=function.tariff_id, name="x")

    with pytest.raises(IntegrityError) as error:
        ingest_metric(pg_session, foreign, make_data(function))

    assert error.value.orig.diag.constraint_name == "fk_metric_client_id_client"


def test_concurrent_api_requests_are_counted_once(pg_engine, pg_session):
    function = make_function(pg_session)
    factory = sessionmaker(bind=pg_engine)
    barrier = Barrier(6)
    body = {
        "event_id": "e1",
        "function_id": function.id,
        "occurred_at": "2026-11-01T10:00:00Z",
        "duration_ms": 1000,
        "memory_mb": 1024,
    }

    def get_test_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    def send(_):
        barrier.wait()
        return TestClient(app).post("/api/v1/metrics", json=body).status_code

    app.dependency_overrides[get_db] = get_test_db
    try:
        with ThreadPoolExecutor(6) as pool:
            codes = list(pool.map(send, range(6)))
    finally:
        app.dependency_overrides.clear()

    assert sorted(codes) == [201, 409, 409, 409, 409, 409]
    assert pg_session.scalar(select(func.count()).select_from(Metric)) == 1


def test_tariff_list_has_one_row_per_tariff(pg_engine, pg_session):
    factory = sessionmaker(bind=pg_engine)
    pg_session.add(Tariff(name="t"))
    pg_session.flush()
    for number, valid_from in ((1, "1970-01-01"), (2, "2026-01-01"), (3, "2100-01-01")):
        pg_session.execute(
            text(
                "INSERT INTO tariff_version (tariff_id, version_number, valid_from, "
                "price_per_call, price_per_ms, price_per_gb_second, cold_start_surcharge, "
                f"params_hash) SELECT id, {number}, '{valid_from}', {number}, 0, 0, 0, "
                "repeat('a', 64) FROM tariff"
            )
        )
    pg_session.commit()

    def get_test_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = get_test_db
    try:
        rows = TestClient(app).get("/api/v1/tariffs").json()
    finally:
        app.dependency_overrides.clear()

    assert [row["price_per_call"] for row in rows] == ["2.000000000"]


def test_version_is_chosen_by_event_time(pg_session):
    function = make_function(pg_session)
    first = pg_session.scalar(select(TariffVersion))
    first_id = first.id
    second = add_version(pg_session, function, 2, datetime(2026, 11, 10, tzinfo=UTC))
    second_id = second.id

    before = version_of(pg_session, function, "e1", datetime(2026, 11, 9, 23, 59, tzinfo=UTC))
    boundary = version_of(pg_session, function, "e2", datetime(2026, 11, 10, tzinfo=UTC))

    assert before == first_id
    assert boundary == second_id


def test_concurrent_publication_creates_one_version(pg_engine, pg_session):
    factory = sessionmaker(bind=pg_engine)
    barrier = Barrier(6)

    def get_test_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = get_test_db
    try:
        tariff_id = TestClient(app).post("/api/v1/tariffs", json={"name": "t"}).json()["id"]
        body = {
            "price_per_call": "1",
            "price_per_ms": "1",
            "price_per_gb_second": "1",
            "cold_start_surcharge": "1",
            "valid_from": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        }

        def publish(_):
            barrier.wait()
            return TestClient(app).post(f"/api/v1/tariffs/{tariff_id}/versions", json=body)

        with ThreadPoolExecutor(6) as pool:
            responses = list(pool.map(publish, range(6)))
    finally:
        app.dependency_overrides.clear()

    assert sorted(r.status_code for r in responses) == [201, 409, 409, 409, 409, 409]
    numbers = pg_session.scalars(select(TariffVersion.version_number).order_by("version_number"))
    assert list(numbers) == [1, 2]


def test_publication_numbers_follow_history(pg_engine, pg_session):
    factory = sessionmaker(bind=pg_engine)

    def get_test_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = get_test_db
    try:
        http = TestClient(app)
        tariff_id = http.post("/api/v1/tariffs", json={"name": "t"}).json()["id"]
        numbers = []
        for days in (1, 2, 3):
            body = {
                "price_per_call": "1",
                "price_per_ms": "1",
                "price_per_gb_second": "1",
                "cold_start_surcharge": "1",
                "valid_from": (datetime.now(UTC) + timedelta(days=days)).isoformat(),
            }
            response = http.post(f"/api/v1/tariffs/{tariff_id}/versions", json=body)
            numbers.append(response.json()["version_number"])
        listing = http.get(f"/api/v1/tariffs/{tariff_id}/versions").json()
    finally:
        app.dependency_overrides.clear()

    assert numbers == [2, 3, 4]
    assert [v["version_number"] for v in listing] == [1, 2, 3, 4]


def test_audit_records_are_written_with_actions(pg_engine, pg_session):
    factory = sessionmaker(bind=pg_engine)

    def get_test_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = get_test_db
    try:
        http = TestClient(app)
        client_id = http.post("/api/v1/clients", json={"name": "c"}).json()["id"]
        tariff_id = http.post("/api/v1/tariffs", json={"name": "t"}).json()["id"]
        http.post(
            "/api/v1/functions", json={"client_id": client_id, "tariff_id": tariff_id, "name": "f"}
        )
    finally:
        app.dependency_overrides.clear()

    rows = pg_session.execute(text("SELECT action, actor FROM audit_log ORDER BY id")).all()
    assert [row.action for row in rows] == [
        "CLIENT_CREATED",
        "TARIFF_CREATED",
        "TARIFF_VERSION_CREATED",
        "FUNCTION_CREATED",
    ]
    assert {row.actor for row in rows} == {"system"}


def test_conflict_and_hash_mismatch_are_persisted(pg_engine, pg_session):
    factory = sessionmaker(bind=pg_engine)
    function = make_function(pg_session)
    body = {
        "event_id": "e1",
        "function_id": function.id,
        "occurred_at": "2026-11-01T10:00:00Z",
        "duration_ms": 1000,
        "memory_mb": 1024,
    }

    def get_test_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = get_test_db
    try:
        http = TestClient(app)
        http.post("/api/v1/metrics", json=body)
        conflict = http.post("/api/v1/metrics", json={**body, "duration_ms": 2000})
        cost = http.get(f"/api/v1/billing/functions/{function.id}/cost")
        log = http.get(
            "/api/v1/audit-log",
            params={"action": "EVENT_CONFLICT", "date_from": "2020-01-01T00:00:00Z"},
        )
    finally:
        app.dependency_overrides.clear()

    assert conflict.status_code == 409
    assert cost.status_code == 500
    rows = pg_session.execute(text("SELECT action FROM audit_log ORDER BY id")).scalars()
    assert list(rows) == ["EVENT_CONFLICT", "HASH_MISMATCH"]
    assert [item["details"]["event_id"] for item in log.json()] == ["e1"]
