import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import get_db
from app.main import app


def use_database(engine):
    factory = sessionmaker(bind=engine)

    def get_test_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = get_test_db


@pytest.fixture
def broken_db_client(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/missing/db.sqlite")
    use_database(engine)
    yield TestClient(app)
    app.dependency_overrides.clear()
    engine.dispose()


def test_health_and_ready(client):
    for url in ("/health", "/ready"):
        response = client.get(url)

        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


def test_ready_returns_503_without_database(broken_db_client):
    response = broken_db_client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}


def test_health_does_not_depend_on_database(broken_db_client):
    assert broken_db_client.get("/health").status_code == 200


@pytest.mark.pg
def test_ready_with_postgresql(pg_engine):
    unreachable = create_engine(
        pg_engine.url.set(host="127.0.0.1", port=1), connect_args={"connect_timeout": 2}
    )
    try:
        use_database(pg_engine)
        available = TestClient(app).get("/ready")
        use_database(unreachable)
        unavailable = TestClient(app).get("/ready")
    finally:
        app.dependency_overrides.clear()
        unreachable.dispose()

    assert available.status_code == 200
    assert unavailable.status_code == 503
