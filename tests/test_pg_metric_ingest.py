from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models import FaasFunction, Metric
from app.services.metric_ingest import IngestStatus, ingest_metric
from tests.test_metric_ingest import make_data, make_function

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
