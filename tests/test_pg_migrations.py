from datetime import UTC, datetime

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.services.payload_hash import payload_hash

pytestmark = pytest.mark.pg


def insert_metric(function_id, client_id, event_id):
    return (
        "INSERT INTO metric (event_id, function_id, client_id, occurred_at, duration_ms, "
        f"memory_mb, is_cold_start, calls_count) VALUES ('{event_id}', {function_id}, "
        f"{client_id}, now(), 1, 1, false, 1)"
    )


def test_0002_fills_metric_client_id(pg_alembic_config, pg_engine, pg_session):
    command.downgrade(pg_alembic_config, "0001")
    with pg_engine.begin() as conn:
        conn.execute(text("INSERT INTO client (id, name) VALUES (1, 'a'), (2, 'b')"))
        conn.execute(text("INSERT INTO tariff (id, name) VALUES (1, 't')"))
        conn.execute(
            text(
                "INSERT INTO faas_function (id, client_id, tariff_id, name) "
                "VALUES (10, 1, 1, 'f1'), (20, 2, 1, 'f2')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO metric (event_id, function_id, occurred_at, duration_ms, "
                "memory_mb, is_cold_start, calls_count) VALUES "
                "('e1', 10, now(), 1, 1, false, 1), ('e2', 20, now(), 1, 1, false, 1)"
            )
        )

    command.upgrade(pg_alembic_config, "0002")

    with pg_engine.begin() as conn:
        rows = conn.execute(text("SELECT event_id, client_id FROM metric ORDER BY event_id")).all()
        nullable = conn.execute(
            text(
                "SELECT is_nullable FROM information_schema.columns "
                "WHERE table_name = 'metric' AND column_name = 'client_id'"
            )
        ).scalar()
        foreign_key = conn.execute(
            text(
                "SELECT count(*) FROM information_schema.table_constraints "
                "WHERE constraint_name = 'fk_metric_client_id_client'"
            )
        ).scalar()
    assert rows == [("e1", 1), ("e2", 2)]
    assert nullable == "NO"
    assert foreign_key == 1


def test_0003_unique_per_client_and_event(pg_alembic_config, pg_engine, pg_session):
    command.downgrade(pg_alembic_config, "0002")
    with pg_engine.begin() as conn:
        conn.execute(text("INSERT INTO client (id, name) VALUES (1, 'a'), (2, 'b')"))
        conn.execute(text("INSERT INTO tariff (id, name) VALUES (1, 't')"))
        conn.execute(
            text(
                "INSERT INTO faas_function (id, client_id, tariff_id, name) "
                "VALUES (10, 1, 1, 'f1'), (20, 2, 1, 'f2')"
            )
        )
        conn.execute(text(insert_metric(10, 1, "e1")))

    command.upgrade(pg_alembic_config, "0003")

    with pg_engine.begin() as conn:
        names = set(
            conn.execute(
                text("SELECT conname FROM pg_constraint WHERE conrelid = 'metric'::regclass")
            ).scalars()
        )
        conn.execute(text(insert_metric(20, 2, "e1")))
    assert "uq_metric_client_id_event_id" in names
    assert "metric_event_id_key" not in names

    with pytest.raises(IntegrityError, match="uq_metric_client_id_event_id"):
        with pg_engine.begin() as conn:
            conn.execute(text(insert_metric(10, 1, "e1")))


def test_0004_fills_payload_hash(pg_alembic_config, pg_engine, pg_session):
    command.downgrade(pg_alembic_config, "0003")
    with pg_engine.begin() as conn:
        conn.execute(text("SET TIME ZONE 'Asia/Yekaterinburg'"))
        conn.execute(text("INSERT INTO client (id, name) VALUES (1, 'a')"))
        conn.execute(text("INSERT INTO tariff (id, name) VALUES (1, 't')"))
        conn.execute(
            text(
                "INSERT INTO faas_function (id, client_id, tariff_id, name) VALUES (10, 1, 1, 'f')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO metric (event_id, function_id, client_id, occurred_at, duration_ms, "
                "memory_mb, is_cold_start, calls_count) VALUES "
                "('e1', 10, 1, '2026-11-01 10:00:00.123456+00', 1000, 1024, true, 2)"
            )
        )

    command.upgrade(pg_alembic_config, "0004")

    with pg_engine.begin() as conn:
        row = conn.execute(text("SELECT payload_hash, hash_version FROM metric")).one()
        nullable = conn.execute(
            text(
                "SELECT is_nullable FROM information_schema.columns "
                "WHERE table_name = 'metric' AND column_name = 'payload_hash'"
            )
        ).scalar()
    expected = payload_hash(
        10, datetime(2026, 11, 1, 10, 0, 0, 123456, tzinfo=UTC), 2, 1000, 1024, True
    )
    assert row == (expected, 1)
    assert nullable == "NO"
