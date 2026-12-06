from datetime import UTC, datetime, timedelta
from decimal import Decimal

from tests.test_api import make_event


def setup_function_with_new_version(client):
    client_id = client.post("/api/v1/clients", json={"name": "c"}).json()["id"]
    tariff_id = client.post("/api/v1/tariffs", json={"name": "t", "price_per_call": "1"}).json()[
        "id"
    ]
    function_id = client.post(
        "/api/v1/functions", json={"client_id": client_id, "tariff_id": tariff_id, "name": "f"}
    ).json()["id"]
    start = datetime.now(UTC) + timedelta(days=1)
    response = client.post(
        f"/api/v1/tariffs/{tariff_id}/versions",
        json={
            "price_per_call": "2",
            "price_per_ms": "0",
            "price_per_gb_second": "0",
            "cold_start_surcharge": "0",
            "valid_from": start.isoformat(),
        },
    )
    assert response.status_code == 201
    return function_id, start


def post_event(client, function_id, event_id, occurred_at):
    response = client.post(
        "/api/v1/metrics",
        json=make_event(function_id, event_id, occurred_at=occurred_at.isoformat()),
    )
    assert response.status_code == 201


def get_cost(client, function_id, **params):
    response = client.get(f"/api/v1/billing/functions/{function_id}/cost", params=params)
    assert response.status_code == 200
    return response.json()


def test_events_in_different_versions_are_priced_separately(client):
    function_id, start = setup_function_with_new_version(client)
    post_event(client, function_id, "e1", start - timedelta(hours=1))
    post_event(client, function_id, "e2", start + timedelta(hours=1))

    cost = get_cost(client, function_id)

    assert cost["events_count"] == 2
    assert Decimal(cost["calls_cost"]) == Decimal("3")


def test_period_inside_one_version_uses_its_price(client):
    function_id, start = setup_function_with_new_version(client)
    post_event(client, function_id, "e1", start - timedelta(hours=1))
    post_event(client, function_id, "e2", start + timedelta(hours=1))

    cost = get_cost(client, function_id, date_from=start.isoformat())

    assert Decimal(cost["calls_cost"]) == Decimal("2")


def test_new_version_does_not_change_historical_cost(client):
    function_id, start = setup_function_with_new_version(client)
    post_event(client, function_id, "e1", start - timedelta(hours=1))
    before = get_cost(client, function_id)

    client.post(
        f"/api/v1/tariffs/{client.get('/api/v1/functions').json()[0]['tariff_id']}/versions",
        json={
            "price_per_call": "100",
            "price_per_ms": "0",
            "price_per_gb_second": "0",
            "cold_start_surcharge": "0",
            "valid_from": (start + timedelta(days=1)).isoformat(),
        },
    )

    assert get_cost(client, function_id) == before


def test_late_event_is_priced_by_old_version(client):
    function_id, start = setup_function_with_new_version(client)
    post_event(client, function_id, "e1", start + timedelta(hours=1))

    post_event(client, function_id, "late", start - timedelta(hours=5))
    cost = get_cost(client, function_id)

    assert Decimal(cost["calls_cost"]) == Decimal("3")


def test_cost_without_metrics_is_zero(client):
    function_id, _ = setup_function_with_new_version(client)

    cost = get_cost(client, function_id)

    assert Decimal(cost["total_cost"]) == 0
    assert cost["events_count"] == 0
