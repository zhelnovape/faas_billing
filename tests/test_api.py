import pytest

from app.core.config import get_settings
from app.core.database import get_db
from app.main import app
from app.models import Metric, TariffVersion


def make_event(function_id, event_id="event-1", **fields):
    event = {
        "event_id": event_id,
        "function_id": function_id,
        "occurred_at": "2026-11-01T10:00:00Z",
        "duration_ms": 1000,
        "memory_mb": 1024,
    }
    event.update(fields)
    return event


def test_create_metric(client, function_id):
    response = client.post("/api/v1/metrics", json=make_event(function_id))

    assert response.status_code == 201
    assert "calls_count" not in response.json()
    assert response.json()["extra_metrics"] == {}
    assert len(client.get("/api/v1/metrics").json()) == 1


def test_duplicate_metric_rejected(client, function_id):
    client.post("/api/v1/metrics", json=make_event(function_id))
    response = client.post("/api/v1/metrics", json=make_event(function_id))

    assert response.status_code == 409
    assert len(client.get("/api/v1/metrics").json()) == 1


def test_invalid_metric_rejected(client, function_id):
    response = client.post("/api/v1/metrics", json=make_event(function_id, duration_ms=-1))

    assert response.status_code == 422


def test_metric_for_unknown_function(client):
    response = client.post("/api/v1/metrics", json=make_event(999))

    assert response.status_code == 404


def test_metrics_stats(client, function_id):
    client.post("/api/v1/metrics", json=make_event(function_id, "e1", is_cold_start=True))
    client.post("/api/v1/metrics", json=make_event(function_id, "e2"))

    stats = client.get("/api/v1/metrics/stats").json()[0]

    assert stats["events_count"] == 2
    assert "calls_count" not in stats
    assert stats["total_duration_ms"] == 2000
    assert stats["cold_starts"] == 1


def test_function_cost_for_period(client, function_id):
    client.post("/api/v1/metrics", json=make_event(function_id, "e1", is_cold_start=True))
    client.post(
        "/api/v1/metrics",
        json=make_event(function_id, "e2", occurred_at="2026-11-05T10:00:00Z"),
    )

    response = client.get(
        f"/api/v1/billing/functions/{function_id}/cost",
        params={"date_from": "2026-11-01T00:00:00Z", "date_to": "2026-11-02T00:00:00Z"},
    )

    assert response.status_code == 200
    assert response.json()["events_count"] == 1
    assert response.json()["total_cost"] == "1.062000"


def test_metrics_stats_billable_values(client, function_id):
    client.post("/api/v1/metrics", json=make_event(function_id, "e1", duration_ms=50, memory_mb=64))

    stats = client.get("/api/v1/metrics/stats").json()[0]

    assert stats["total_duration_ms"] == 50
    assert stats["gb_seconds"] == "0.003125"
    assert stats["billable_duration_ms"] == 100
    assert stats["billable_gb_seconds"] == "0.0125"


def test_naive_dates_are_treated_as_utc(client, function_id):
    client.post("/api/v1/metrics", json=make_event(function_id, occurred_at="2026-11-01T10:00:00"))

    created = client.get("/api/v1/metrics").json()[0]
    in_period = client.get(
        "/api/v1/metrics/stats",
        params={"date_from": "2026-11-01T10:00:00", "date_to": "2026-11-01T10:00:01"},
    ).json()
    before = client.get("/api/v1/metrics/stats", params={"date_to": "2026-11-01T10:00:00Z"}).json()

    assert created["occurred_at"].startswith("2026-11-01T10:00:00")
    assert len(in_period) == 1
    assert before == []


def test_offset_dates_are_converted_to_utc(client, function_id):
    client.post(
        "/api/v1/metrics", json=make_event(function_id, occurred_at="2026-11-01T13:00:00+03:00")
    )

    stats = client.get(
        "/api/v1/metrics/stats",
        params={"date_from": "2026-11-01T10:00:00Z", "date_to": "2026-11-01T10:00:01Z"},
    ).json()

    assert len(stats) == 1


def get_metrics_from_db():
    db = next(app.dependency_overrides[get_db]())
    try:
        return db.query(Metric).all()
    finally:
        db.close()


def test_metric_client_id_is_taken_from_function(client, function_id):
    function = client.get("/api/v1/functions").json()[0]

    response = client.post("/api/v1/metrics", json=make_event(function_id, client_id=999))

    assert response.status_code == 201
    assert "client_id" not in response.json()
    assert [m.client_id for m in get_metrics_from_db()] == [function["client_id"]]


def create_function(client, name, tariff_id):
    client_id = client.post("/api/v1/clients", json={"name": name}).json()["id"]
    response = client.post(
        "/api/v1/functions", json={"client_id": client_id, "tariff_id": tariff_id, "name": name}
    )
    return response.json()["id"]


def test_same_event_id_for_different_clients(client, function_id):
    tariff_id = client.get("/api/v1/functions").json()[0]["tariff_id"]
    other_function_id = create_function(client, "Other client", tariff_id)

    first = client.post("/api/v1/metrics", json=make_event(function_id))
    second = client.post("/api/v1/metrics", json=make_event(other_function_id))
    repeat = client.post("/api/v1/metrics", json=make_event(other_function_id))

    assert first.status_code == 201
    assert second.status_code == 201
    assert repeat.status_code == 409
    assert len(client.get("/api/v1/metrics").json()) == 2


def test_metric_payload_hash_is_saved(client, function_id):
    client.post("/api/v1/metrics", json=make_event(function_id, "e1"))
    client.post("/api/v1/metrics", json=make_event(function_id, "e2"))

    first, second = get_metrics_from_db()

    assert len(first.payload_hash) == 64
    assert first.payload_hash == second.payload_hash
    assert first.hash_version == 2


def test_batch_saves_payload_hash_and_version(client, function_id):
    events = [make_event(function_id, "e1"), make_event(function_id, "e2")]
    client.post("/api/v1/metrics/batch", json={"events": events})

    first, second = get_metrics_from_db()

    assert len(first.payload_hash) == 64
    assert first.payload_hash == second.payload_hash
    assert first.hash_version == 2


@pytest.mark.parametrize(
    "fields",
    [
        {"duration_ms": 86_400_001},
        {"memory_mb": 1_048_577},
        {"function_id": 2**63},
        {"extra_metrics": {"bytes": 1e12 + 1}},
        {"extra_metrics": {"bytes": 1e308}},
    ],
)
def test_too_large_numbers_are_rejected(client, function_id, fields):
    event = {**make_event(function_id), **fields}

    assert client.post("/api/v1/metrics", json=event).status_code == 422
    assert client.post("/api/v1/metrics/batch", json={"events": [event]}).status_code == 422
    assert client.get("/api/v1/metrics").json() == []


def test_maximum_numbers_are_accepted(client, function_id):
    event = make_event(
        function_id,
        duration_ms=86_400_000,
        memory_mb=1_048_576,
        extra_metrics={"bytes": 1e12},
    )

    assert client.post("/api/v1/metrics", json=event).status_code == 201


def test_conflicting_metric_rejected_with_same_error(client, function_id):
    client.post("/api/v1/metrics", json=make_event(function_id))

    response = client.post("/api/v1/metrics", json=make_event(function_id, duration_ms=2000))

    assert response.status_code == 409
    assert response.json() == {"detail": "Event already exists"}
    assert [m.duration_ms for m in get_metrics_from_db()] == [1000]


def test_duplicate_metric_has_same_error(client, function_id):
    client.post("/api/v1/metrics", json=make_event(function_id))

    response = client.post("/api/v1/metrics", json=make_event(function_id))

    assert response.status_code == 409
    assert response.json() == {"detail": "Event already exists"}


def test_metric_is_linked_to_tariff_version(client, function_id, db_rows):
    client.post("/api/v1/metrics", json=make_event(function_id))

    version = db_rows(TariffVersion)[0]

    assert [m.tariff_version_id for m in db_rows(Metric)] == [version.id]


def test_extra_metrics_are_stored_and_returned(client, function_id):
    event = make_event(function_id, extra_metrics={"gpu_ms": 12.5, "requests": 3})

    response = client.post("/api/v1/metrics", json=event)

    assert response.status_code == 201
    assert response.json()["extra_metrics"] == {"gpu_ms": 12.5, "requests": 3}
    assert client.get("/api/v1/metrics").json()[0]["extra_metrics"] == {
        "gpu_ms": 12.5,
        "requests": 3,
    }


@pytest.mark.parametrize(
    "extra",
    [{"gpu_ms": -1}, {"gpu_ms": "many"}, {"": 1}, {"x" * 65: 1}, {f"m{i}": 1 for i in range(21)}],
)
def test_invalid_extra_metrics_rejected(client, function_id, extra):
    response = client.post("/api/v1/metrics", json=make_event(function_id, extra_metrics=extra))

    assert response.status_code == 422


def test_same_event_with_other_extra_metrics_is_conflict(client, function_id):
    client.post("/api/v1/metrics", json=make_event(function_id, extra_metrics={"a": 1}))
    response = client.post("/api/v1/metrics", json=make_event(function_id, extra_metrics={"a": 2}))

    assert response.status_code == 409


def test_batch_accepts_all_events(client, function_id):
    events = [make_event(function_id, f"e{i}") for i in range(3)]

    response = client.post("/api/v1/metrics/batch", json={"events": events})

    assert response.status_code == 200
    body = response.json()
    assert body["accepted"] == 3
    assert [item["status"] for item in body["results"]] == ["accepted"] * 3
    assert client.get("/api/v1/metrics/stats").json()[0]["events_count"] == 3


def test_batch_retry_is_idempotent(client, function_id):
    events = [make_event(function_id, "e1"), make_event(function_id, "e2")]
    client.post("/api/v1/metrics/batch", json={"events": events})

    response = client.post("/api/v1/metrics/batch", json={"events": events})

    assert response.json()["duplicates"] == 2
    assert response.json()["accepted"] == 0
    assert len(client.get("/api/v1/metrics").json()) == 2


def test_batch_reports_duplicates_and_conflicts(client, function_id):
    client.post("/api/v1/metrics", json=make_event(function_id, "e1"))
    client.post("/api/v1/metrics", json=make_event(function_id, "e2"))
    events = [
        make_event(function_id, "e1"),
        make_event(function_id, "e2", duration_ms=5),
        make_event(function_id, "e3"),
    ]

    body = client.post("/api/v1/metrics/batch", json={"events": events}).json()

    assert [item["status"] for item in body["results"]] == ["duplicate", "conflict", "accepted"]
    assert (body["accepted"], body["duplicates"], body["conflicts"]) == (1, 1, 1)


def test_batch_with_repeated_event_id_inside(client, function_id):
    events = [make_event(function_id, "e1"), make_event(function_id, "e1")]

    body = client.post("/api/v1/metrics/batch", json={"events": events}).json()

    assert [item["status"] for item in body["results"]] == ["accepted", "duplicate"]
    assert len(client.get("/api/v1/metrics").json()) == 1


def test_batch_with_unknown_function_saves_nothing(client, function_id):
    events = [make_event(function_id, "e1"), make_event(999, "e2")]

    response = client.post("/api/v1/metrics/batch", json={"events": events})

    assert response.status_code == 404
    assert client.get("/api/v1/metrics").json() == []


def test_batch_with_invalid_event_saves_nothing(client, function_id):
    events = [make_event(function_id, "e1"), make_event(function_id, "e2", duration_ms=-1)]

    response = client.post("/api/v1/metrics/batch", json={"events": events})

    assert response.status_code == 422
    assert client.get("/api/v1/metrics").json() == []


def test_empty_batch_rejected(client):
    assert client.post("/api/v1/metrics/batch", json={"events": []}).status_code == 422


def test_batch_size_is_limited(client, function_id):
    size = get_settings().max_batch_size + 1
    events = [make_event(function_id, f"e{i}") for i in range(size)]

    response = client.post("/api/v1/metrics/batch", json={"events": events})

    assert response.status_code == 413


def test_calls_count_is_rejected(client, function_id):
    response = client.post("/api/v1/metrics", json=make_event(function_id, calls_count=2))

    assert response.status_code == 422
    assert client.get("/api/v1/metrics").json() == []


def test_batch_with_calls_count_saves_nothing(client, function_id):
    events = [make_event(function_id, "e1"), make_event(function_id, "e2", calls_count=2)]

    response = client.post("/api/v1/metrics/batch", json={"events": events})

    assert response.status_code == 422
    assert client.get("/api/v1/metrics").json() == []


def test_metrics_list_pagination(client, function_id):
    for i in range(5):
        client.post("/api/v1/metrics", json=make_event(function_id, f"e{i}"))

    first = client.get("/api/v1/metrics", params={"limit": 2}).json()
    second = client.get("/api/v1/metrics", params={"limit": 2, "offset": 2}).json()
    last = client.get("/api/v1/metrics", params={"limit": 2, "offset": 4}).json()

    assert [len(first), len(second), len(last)] == [2, 2, 1]
    ids = [item["id"] for item in first + second + last]
    assert ids == sorted(ids, reverse=True)
    assert client.get("/api/v1/metrics", params={"offset": 5}).json() == []


def test_metrics_list_default_limit(client, function_id):
    events = [make_event(function_id, f"e{i}") for i in range(101)]
    client.post("/api/v1/metrics/batch", json={"events": events})

    assert len(client.get("/api/v1/metrics").json()) == 100
    assert len(client.get("/api/v1/metrics", params={"limit": 1000}).json()) == 101


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 1001}, {"offset": -1}])
def test_metrics_list_rejects_bad_paging(client, params):
    assert client.get("/api/v1/metrics", params=params).status_code == 422
