import json

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.core.config import Settings, get_settings
from app.core.database import make_engine
from app.models import AuditLog, Client, Metric
from tests.test_api import make_event

MAX_BYTES = get_settings().max_body_bytes
HEADERS = {"Content-Type": "application/json"}


def client_body(size):
    body = json.dumps({"name": "c"}).encode()
    return body + b" " * (size - len(body))


def chunks(body):
    for start in range(0, len(body), 65536):
        yield body[start : start + 65536]


def test_body_at_limit_is_accepted(client):
    response = client.post("/api/v1/clients", content=client_body(MAX_BYTES), headers=HEADERS)

    assert response.status_code == 201


@pytest.mark.parametrize(
    "url",
    [
        "/api/v1/clients",
        "/api/v1/tariffs",
        "/api/v1/tariffs/1/versions",
        "/api/v1/functions",
        "/api/v1/metrics",
    ],
)
def test_too_large_body_is_rejected(client, db_rows, url):
    response = client.post(url, content=client_body(MAX_BYTES + 1), headers=HEADERS)

    assert response.status_code == 413
    assert response.json() == {"detail": "Request body too large"}
    assert response.headers["X-Request-Id"]
    assert db_rows(Client) == []
    assert db_rows(AuditLog) == []


def test_actual_size_is_checked_without_content_length(client, db_rows):
    small = client.post("/api/v1/clients", content=chunks(client_body(100)), headers=HEADERS)
    large = client.post(
        "/api/v1/clients", content=chunks(client_body(MAX_BYTES + 1)), headers=HEADERS
    )

    assert "content-length" not in large.request.headers
    assert small.status_code == 201
    assert large.status_code == 413
    assert len(db_rows(Client)) == 1


def test_false_content_length_does_not_bypass_limit(client, db_rows):
    response = client.post(
        "/api/v1/clients",
        content=client_body(MAX_BYTES + 1),
        headers={**HEADERS, "Content-Length": "10"},
    )

    assert response.status_code == 413
    assert db_rows(Client) == []


@pytest.fixture
def events(client, function_id, db_rows):
    for day in (1, 2, 3):
        event = make_event(function_id, event_id=f"e{day}", occurred_at=f"2026-11-0{day}T12:00:00Z")
        client.post("/api/v1/metrics", json=event)
    assert len(db_rows(Metric)) == 3


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({}, ["e3", "e2", "e1"]),
        ({"limit": 2}, ["e3", "e2"]),
        ({"date_from": "2026-11-02T12:00:00Z"}, ["e3", "e2"]),
        ({"date_to": "2026-11-02T12:00:00Z"}, ["e1"]),
        ({"date_from": "2026-11-02T00:00:00", "limit": 1}, ["e3"]),
    ],
)
def test_metrics_list_filters(client, events, params, expected):
    response = client.get("/api/v1/metrics", params=params)

    assert [item["event_id"] for item in response.json()] == expected


@pytest.mark.parametrize("limit", [0, 1001])
def test_metrics_limit_is_bounded(client, limit):
    assert client.get("/api/v1/metrics", params={"limit": limit}).status_code == 422


@pytest.mark.pg
def test_database_timeouts_and_pool(pg_engine):
    settings = Settings(db_statement_timeout_ms=100, db_pool_size=2, db_max_overflow=0)
    engine = make_engine(pg_engine.url, settings)
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SHOW statement_timeout")).scalar() == "100ms"
            with pytest.raises(OperationalError, match="statement timeout"):
                conn.execute(text("SELECT pg_sleep(2)"))
        assert engine.pool.size() == 2
    finally:
        engine.dispose()
