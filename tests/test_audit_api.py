from datetime import UTC, datetime

import pytest

from app.core.database import get_db
from app.main import app
from app.models import AuditLog

URL = "/api/v1/audit-log"


def add_records(*records):
    db = next(app.dependency_overrides[get_db]())
    for day, action, entity_type, entity_id in records:
        db.add(
            AuditLog(
                ts=datetime(2026, 11, day, 12, tzinfo=UTC),
                actor="system",
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
            )
        )
    db.commit()
    db.close()


@pytest.fixture
def records(client):
    add_records(
        (1, "CLIENT_CREATED", "client", 1),
        (2, "TARIFF_CREATED", "tariff", 1),
        (3, "CLIENT_CREATED", "client", 2),
    )


def days(response):
    return [int(item["ts"][8:10]) for item in response.json()]


def test_audit_log_returns_newest_first(client, function_id):
    response = client.get(URL)

    assert response.status_code == 200
    body = response.json()
    assert [item["action"] for item in body] == [
        "FUNCTION_CREATED",
        "TARIFF_VERSION_CREATED",
        "TARIFF_CREATED",
        "CLIENT_CREATED",
    ]
    assert body[0]["entity_id"] == function_id
    assert body[0]["details"]["name"] == "test-function"
    assert body[0]["actor"] == "system"
    assert body[0]["ts"].endswith("Z")


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"action": "CLIENT_CREATED"}, [3, 1]),
        ({"entity_type": "tariff"}, [2]),
        ({"entity_type": "client", "entity_id": 2}, [3]),
        ({"actor": "nobody"}, []),
        ({"date_from": "2026-11-02T12:00:00Z"}, [3, 2]),
        ({"date_to": "2026-11-02T12:00:00Z"}, [1]),
        ({"limit": 2}, [3, 2]),
        ({"limit": 2, "offset": 1}, [2, 1]),
        ({"offset": 3}, []),
    ],
)
def test_audit_log_filters(client, records, params, expected):
    assert days(client.get(URL, params=params)) == expected


def test_default_limit(client):
    add_records(*[(1, "CLIENT_CREATED", "client", i) for i in range(101)])

    assert len(client.get(URL).json()) == 100
    assert len(client.get(URL, params={"limit": 500}).json()) == 101


@pytest.mark.parametrize("limit", [0, 501])
def test_limit_is_bounded(client, limit):
    assert client.get(URL, params={"limit": limit}).status_code == 422


def test_negative_offset_is_rejected(client):
    assert client.get(URL, params={"offset": -1}).status_code == 422


def test_pages_do_not_overlap(client):
    add_records(*[(1, "CLIENT_CREATED", "client", i) for i in range(5)])

    first = client.get(URL, params={"limit": 3}).json()
    second = client.get(URL, params={"limit": 3, "offset": 3}).json()

    assert len(first) == 3
    assert len(second) == 2
    assert not {item["id"] for item in first} & {item["id"] for item in second}


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_audit_log_is_read_only(client, method):
    assert getattr(client, method)(URL).status_code == 405
