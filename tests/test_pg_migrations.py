import hashlib
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.services.params_hash import params_hash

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
    canonical = (
        '{"calls_count":2,"duration_ms":1000,"function_id":10,"is_cold_start":true,'
        '"memory_mb":1024,"occurred_at":"2026-11-01T10:00:00.123Z"}'
    )
    expected = hashlib.sha256(canonical.encode()).hexdigest()
    assert row == (expected, 1)
    assert nullable == "NO"


def insert_version(tariff_id, number, valid_from="now()"):
    return (
        "INSERT INTO tariff_version (tariff_id, version_number, valid_from, price_per_call, "
        "price_per_ms, price_per_gb_second, cold_start_surcharge) VALUES "
        f"({tariff_id}, {number}, {valid_from}, 0.01, 0.001, 0.002, 0.05)"
    )


def test_0005_resets_valid_from_and_fills_hash(pg_alembic_config, pg_engine, pg_session):
    command.downgrade(pg_alembic_config, "0004")
    with pg_engine.begin() as conn:
        conn.execute(text("INSERT INTO tariff (id, name) VALUES (1, 't')"))
        conn.execute(text(insert_version(1, 1)))

    command.upgrade(pg_alembic_config, "0005")

    with pg_engine.begin() as conn:
        row = conn.execute(text("SELECT valid_from, params_hash FROM tariff_version")).one()
        names = set(
            conn.execute(
                text(
                    "SELECT conname FROM pg_constraint WHERE conrelid = 'tariff_version'::regclass"
                )
            ).scalars()
        )
    expected = params_hash(Decimal("0.01"), Decimal("0.001"), Decimal("0.002"), Decimal("0.05"))
    assert row.valid_from == datetime(1970, 1, 1, tzinfo=UTC)
    assert row.params_hash == expected
    assert "uq_tariff_version_tariff_id_version_number" in names
    assert "uq_tariff_version_tariff_id_valid_from" in names


def test_0005_stops_when_tariff_has_several_versions(pg_alembic_config, pg_engine, pg_session):
    command.downgrade(pg_alembic_config, "0004")
    with pg_engine.begin() as conn:
        conn.execute(text("INSERT INTO tariff (id, name) VALUES (1, 't')"))
        conn.execute(text(insert_version(1, 1)))
        conn.execute(text(insert_version(1, 2)))

    with pytest.raises(RuntimeError, match="Tariffs without exactly one version: 1"):
        command.upgrade(pg_alembic_config, "0005")

    with pg_engine.begin() as conn:
        conn.execute(text("DELETE FROM tariff_version WHERE version_number = 2"))
        columns = conn.execute(
            text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_name = 'tariff_version' AND column_name = 'params_hash'"
            )
        ).scalar()
    assert columns == 0


def prepare_tariff_with_metric(conn, versions):
    conn.execute(text("INSERT INTO client (id, name) VALUES (1, 'a')"))
    conn.execute(text("INSERT INTO tariff (id, name) VALUES (1, 't')"))
    for number in range(1, versions + 1):
        conn.execute(
            text(
                "INSERT INTO tariff_version (tariff_id, version_number, valid_from, "
                "price_per_call, price_per_ms, price_per_gb_second, cold_start_surcharge, "
                f"params_hash) VALUES (1, {number}, '2026-0{number}-01', 0, 0, 0, 0, '{'a' * 64}')"
            )
        )
    conn.execute(
        text("INSERT INTO faas_function (id, client_id, tariff_id, name) VALUES (10, 1, 1, 'f')")
    )
    conn.execute(
        text(
            "INSERT INTO metric (event_id, function_id, client_id, occurred_at, duration_ms, "
            "memory_mb, is_cold_start, calls_count, payload_hash) VALUES "
            f"('e1', 10, 1, now(), 1, 1, false, 1, '{'b' * 64}')"
        )
    )


def test_0006_links_metrics_to_single_version(pg_alembic_config, pg_engine, pg_session):
    command.downgrade(pg_alembic_config, "0005")
    with pg_engine.begin() as conn:
        prepare_tariff_with_metric(conn, 1)

    command.upgrade(pg_alembic_config, "0006")

    with pg_engine.begin() as conn:
        linked = conn.execute(
            text("SELECT m.tariff_version_id = v.id FROM metric m, tariff_version v")
        ).scalar()
        nullable = conn.execute(
            text(
                "SELECT is_nullable FROM information_schema.columns "
                "WHERE table_name = 'metric' AND column_name = 'tariff_version_id'"
            )
        ).scalar()
        foreign_keys = conn.execute(
            text(
                "SELECT count(*) FROM pg_constraint "
                "WHERE conname = 'fk_metric_tariff_version_id_tariff_version'"
            )
        ).scalar()
    assert linked is True
    assert nullable == "NO"
    assert foreign_keys == 1


def test_0006_stops_when_history_is_ambiguous(pg_alembic_config, pg_engine, pg_session):
    command.downgrade(pg_alembic_config, "0005")
    with pg_engine.begin() as conn:
        prepare_tariff_with_metric(conn, 2)

    with pytest.raises(RuntimeError, match="not exactly one version: 1"):
        command.upgrade(pg_alembic_config, "0006")

    with pg_engine.begin() as conn:
        columns = conn.execute(
            text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_name = 'metric' AND column_name = 'tariff_version_id'"
            )
        ).scalar()
    assert columns == 0


def test_0007_forbids_changing_tariff_versions(pg_engine, pg_session):
    with pg_engine.begin() as conn:
        conn.execute(text("INSERT INTO tariff (id, name) VALUES (1, 't')"))
        conn.execute(
            text(
                "INSERT INTO tariff_version (tariff_id, version_number, valid_from, "
                "price_per_call, price_per_ms, price_per_gb_second, cold_start_surcharge, "
                f"params_hash) VALUES (1, 1, '2026-01-01', 0, 0, 0, 0, '{'a' * 64}')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO tariff_version (tariff_id, version_number, valid_from, "
                "price_per_call, price_per_ms, price_per_gb_second, cold_start_surcharge, "
                f"params_hash) VALUES (1, 2, '2026-02-01', 0, 0, 0, 0, '{'a' * 64}')"
            )
        )

    with pytest.raises(DBAPIError, match="tariff_version is immutable"):
        with pg_engine.begin() as conn:
            conn.execute(text("UPDATE tariff_version SET price_per_call = 1"))
    with pytest.raises(DBAPIError, match="tariff_version is immutable"):
        with pg_engine.begin() as conn:
            conn.execute(text("DELETE FROM tariff_version WHERE version_number = 2"))

    with pg_engine.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM tariff_version")).scalar() == 2


def test_0008_audit_log_is_append_only(pg_alembic_config, pg_engine, pg_session):
    command.downgrade(pg_alembic_config, "0007")
    command.upgrade(pg_alembic_config, "0008")
    with pg_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO audit_log (actor, action, entity_type, details) "
                "VALUES ('system', 'TEST', 'client', '{\"a\": 1}')"
            )
        )

    with pytest.raises(DBAPIError, match="audit_log is append-only"):
        with pg_engine.begin() as conn:
            conn.execute(text("UPDATE audit_log SET actor = 'x'"))
    with pytest.raises(DBAPIError, match="audit_log is append-only"):
        with pg_engine.begin() as conn:
            conn.execute(text("DELETE FROM audit_log"))

    with pg_engine.begin() as conn:
        row = conn.execute(text("SELECT actor, ts, details FROM audit_log")).one()
    assert row.actor == "system"
    assert row.ts is not None
    assert row.details == {"a": 1}


def insert_metric_with_calls(conn, calls_count):
    conn.execute(text("INSERT INTO client (id, name) VALUES (1, 'a')"))
    conn.execute(text("INSERT INTO tariff (id, name) VALUES (1, 't')"))
    conn.execute(
        text(
            "INSERT INTO tariff_version (tariff_id, version_number, valid_from, price_per_call, "
            "price_per_ms, price_per_gb_second, cold_start_surcharge, params_hash) "
            f"VALUES (1, 1, now(), 0, 0, 0, 0, '{'a' * 64}')"
        )
    )
    conn.execute(
        text("INSERT INTO faas_function (id, client_id, tariff_id, name) VALUES (10, 1, 1, 'f')")
    )
    conn.execute(
        text(
            "INSERT INTO metric (event_id, function_id, client_id, tariff_version_id, occurred_at, "
            "duration_ms, memory_mb, is_cold_start, calls_count, payload_hash) VALUES "
            f"('e1', 10, 1, 1, '2026-11-01 10:00:00+00', 1000, 1024, true, {calls_count}, "
            f"'{'b' * 64}')"
        )
    )


def test_0009_replaces_calls_count_with_extra_metrics(pg_alembic_config, pg_engine, pg_session):
    command.downgrade(pg_alembic_config, "0008")
    with pg_engine.begin() as conn:
        insert_metric_with_calls(conn, 1)

    command.upgrade(pg_alembic_config, "0009")

    with pg_engine.begin() as conn:
        row = conn.execute(
            text("SELECT payload_hash, hash_version, extra_metrics FROM metric")
        ).one()
        columns = set(
            conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = 'metric'"
                )
            ).scalars()
        )
    canonical = (
        '{"duration_ms":1000,"extra_metrics":{},"function_id":10,"is_cold_start":true,'
        '"memory_mb":1024,"occurred_at":"2026-11-01T10:00:00.000Z"}'
    )
    assert row.payload_hash == hashlib.sha256(canonical.encode()).hexdigest()
    assert row.hash_version == 2
    assert row.extra_metrics == {}
    assert "calls_count" not in columns


def test_0009_stops_when_metric_has_several_calls(pg_alembic_config, pg_engine, pg_session):
    command.downgrade(pg_alembic_config, "0008")
    with pg_engine.begin() as conn:
        insert_metric_with_calls(conn, 3)

    with pytest.raises(RuntimeError, match="Metrics with calls_count <> 1: 1"):
        command.upgrade(pg_alembic_config, "0009")

    with pg_engine.begin() as conn:
        assert conn.execute(text("SELECT calls_count FROM metric")).scalar() == 3
