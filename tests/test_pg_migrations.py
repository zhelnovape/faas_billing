import pytest
from alembic import command
from sqlalchemy import text

pytestmark = pytest.mark.pg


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
