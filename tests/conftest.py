import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.main import app


def make_alembic_config(url):
    config = Config("alembic.ini")
    config.set_main_option(
        "sqlalchemy.url", url.render_as_string(hide_password=False).replace("%", "%%")
    )
    return config


@pytest.fixture(scope="session")
def pg_engine():
    settings = get_settings()
    if not settings.database_url_test:
        pytest.skip("DATABASE_URL_TEST не задан")
    test_url = make_url(settings.database_url_test)
    if test_url == make_url(settings.database_url):
        pytest.fail("DATABASE_URL_TEST совпадает с рабочей БД")

    admin_engine = create_engine(test_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": test_url.database},
            ).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{test_url.database}"'))
    except OperationalError:
        pytest.skip("PostgreSQL недоступен")
    finally:
        admin_engine.dispose()

    engine = create_engine(test_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))

    command.upgrade(make_alembic_config(test_url), "head")

    yield engine
    engine.dispose()


@pytest.fixture
def pg_alembic_config(pg_engine):
    config = make_alembic_config(pg_engine.url)
    yield config
    command.upgrade(config, "head")


@pytest.fixture
def pg_session(pg_engine):
    session = sessionmaker(bind=pg_engine)()
    yield session
    session.close()
    with pg_engine.begin() as conn:
        tables = conn.execute(
            text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
            )
        ).scalars()
        names = ", ".join(f'"{name}"' for name in tables)
        if names:
            conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


def make_sqlite_engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def disable_pysqlite_transaction_control(dbapi_connection, connection_record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def emit_begin(connection):
        connection.exec_driver_sql("BEGIN")

    Base.metadata.create_all(engine)
    return engine


@pytest.fixture
def sqlite_session():
    engine = make_sqlite_engine()
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def client():
    engine = make_sqlite_engine()
    TestSession = sessionmaker(bind=engine)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def db_rows(client):
    def get_rows(model):
        db = next(app.dependency_overrides[get_db]())
        try:
            return db.query(model).all()
        finally:
            db.close()

    return get_rows


@pytest.fixture
def function_id(client):
    client_id = client.post("/api/v1/clients", json={"name": "Test client"}).json()["id"]
    tariff_id = client.post(
        "/api/v1/tariffs",
        json={
            "name": "Test tariff",
            "price_per_call": "0.01",
            "price_per_ms": "0.001",
            "price_per_gb_second": "0.002",
            "cold_start_surcharge": "0.05",
        },
    ).json()["id"]
    response = client.post(
        "/api/v1/functions",
        json={"client_id": client_id, "tariff_id": tariff_id, "name": "test-function"},
    )
    return response.json()["id"]
