import pytest
from sqlalchemy import text

pytestmark = pytest.mark.pg


def test_schema_created_by_alembic(pg_session):
    tables = set(
        pg_session.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).scalars()
    )
    assert {"client", "tariff", "faas_function", "alembic_version"} <= tables
    version = pg_session.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert version is not None
