import logging

import pytest

from app.core.database import get_db
from app.main import app
from app.models import AuditLog, Client

URL = "/api/v1/clients"


def test_request_id_is_generated(client):
    first = client.get(URL).headers["X-Request-Id"]
    second = client.get(URL).headers["X-Request-Id"]

    assert len(first) == 32
    assert first != second


def test_request_id_from_client_is_kept(client):
    response = client.get(URL, headers={"X-Request-Id": "abc-123"})

    assert response.headers["X-Request-Id"] == "abc-123"


@pytest.mark.parametrize("value", ["a" * 65, "two words", ""])
def test_invalid_request_id_is_replaced(client, value):
    response = client.get(URL, headers={"X-Request-Id": value})

    assert response.headers["X-Request-Id"] != value
    assert len(response.headers["X-Request-Id"]) == 32


def test_request_id_is_in_error_responses(client):
    for response in (client.get("/api/v1/unknown"), client.post(URL, json={})):
        assert response.headers["X-Request-Id"]


def test_request_id_is_logged_and_audited(client, db_rows, caplog):
    with caplog.at_level(logging.INFO, logger="app.requests"):
        client.post(URL, json={"name": "c"}, headers={"X-Request-Id": "req-1"})

    assert "request_id=req-1 POST /api/v1/clients 201" in caplog.text
    assert db_rows(AuditLog)[0].request_id == "req-1"


@pytest.mark.parametrize("debug", [False, True])
def test_unexpected_error_is_safe(client, db_rows, caplog, monkeypatch, debug):
    def fail(*args, **kwargs):
        raise RuntimeError("secret details")

    monkeypatch.setattr(app, "debug", debug)
    monkeypatch.setattr(app, "middleware_stack", None)
    db = next(app.dependency_overrides[get_db]())
    monkeypatch.setattr(type(db), "commit", fail)

    response = client.post(URL, json={"name": "c"}, headers={"X-Request-Id": "req-2"})

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal Server Error"}
    assert response.headers["X-Request-Id"] == "req-2"
    assert "request_id=req-2 unhandled error" in caplog.text
    assert "secret details" in caplog.text
    assert db_rows(Client) == []
    assert db_rows(AuditLog) == []
