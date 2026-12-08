from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.core.database import get_db
from app.core.time import EPOCH
from app.main import app
from app.models import TariffVersion
from app.services.params_hash import params_hash


def test_first_version_starts_at_epoch_by_default(client, db_rows):
    response = client.post("/api/v1/tariffs", json={"name": "t", "price_per_call": "0.01"})

    assert response.status_code == 201
    assert set(response.json()) == {
        "id",
        "name",
        "price_per_call",
        "price_per_ms",
        "price_per_gb_second",
        "cold_start_surcharge",
    }
    version = db_rows(TariffVersion)[0]
    assert version.version_number == 1
    assert version.valid_from.replace(tzinfo=UTC) == EPOCH
    assert len(version.params_hash) == 64


def test_first_version_accepts_valid_from(client, db_rows):
    client.post("/api/v1/tariffs", json={"name": "t", "valid_from": "2026-11-01T00:00:00"})

    version = db_rows(TariffVersion)[0]

    assert version.valid_from.replace(tzinfo=UTC) == datetime(2026, 11, 1, tzinfo=UTC)


def add_version(tariff_id, number, valid_from, price_per_call):
    prices = {
        "price_per_call": Decimal(price_per_call),
        "price_per_ms": Decimal(0),
        "price_per_gb_second": Decimal(0),
        "cold_start_surcharge": Decimal(0),
    }
    db = next(app.dependency_overrides[get_db]())
    db.add(
        TariffVersion(
            tariff_id=tariff_id,
            version_number=number,
            valid_from=valid_from,
            params_hash=params_hash(**prices),
            **prices,
        )
    )
    db.commit()
    db.close()


def create_tariff(client, **fields):
    return client.post("/api/v1/tariffs", json={"name": "t", **fields}).json()["id"]


def test_list_has_one_row_per_tariff_with_latest_version(client):
    first = create_tariff(client, price_per_call="1")
    second = create_tariff(client, price_per_call="5")
    add_version(first, 2, datetime(2026, 1, 1, tzinfo=UTC), "2")
    add_version(first, 3, datetime(2026, 6, 1, tzinfo=UTC), "3")

    rows = client.get("/api/v1/tariffs").json()

    assert [(row["id"], row["price_per_call"]) for row in rows] == [
        (first, "3.000000000"),
        (second, "5.000000000"),
    ]


def test_list_skips_version_that_has_not_started(client):
    tariff_id = create_tariff(client, price_per_call="1")
    add_version(tariff_id, 2, datetime(2100, 1, 1, tzinfo=UTC), "9")

    rows = client.get("/api/v1/tariffs").json()

    assert len(rows) == 1
    assert rows[0]["price_per_call"] == "1.000000000"


def test_list_shows_first_version_even_if_not_started(client):
    tariff_id = create_tariff(client, price_per_call="1", valid_from="2100-01-01T00:00:00Z")
    add_version(tariff_id, 2, datetime(2101, 1, 1, tzinfo=UTC), "9")

    rows = client.get("/api/v1/tariffs").json()

    assert len(rows) == 1
    assert rows[0]["price_per_call"] == "1.000000000"


def future(days=1):
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


def version_body(**changes):
    body = {
        "price_per_call": "0.02",
        "price_per_ms": "0.002",
        "price_per_gb_second": "0.004",
        "cold_start_surcharge": "0.1",
        "valid_from": future(),
    }
    body.update(changes)
    return body


def test_publish_version(client, db_rows):
    tariff_id = create_tariff(client, price_per_call="0.01")
    body = version_body()

    response = client.post(f"/api/v1/tariffs/{tariff_id}/versions", json=body)

    assert response.status_code == 201
    created = response.json()
    assert created["version_number"] == 2
    assert created["tariff_id"] == tariff_id
    assert Decimal(created["price_per_call"]) == Decimal("0.02")
    assert created["params_hash"] == db_rows(TariffVersion)[1].params_hash
    assert len(created["params_hash"]) == 64


def test_published_versions_are_numbered_in_order(client):
    tariff_id = create_tariff(client)

    first = client.post(
        f"/api/v1/tariffs/{tariff_id}/versions", json=version_body(valid_from=future(1))
    )
    second = client.post(
        f"/api/v1/tariffs/{tariff_id}/versions", json=version_body(valid_from=future(2))
    )
    listing = client.get(f"/api/v1/tariffs/{tariff_id}/versions").json()

    assert [first.json()["version_number"], second.json()["version_number"]] == [2, 3]
    assert [v["version_number"] for v in listing] == [1, 2, 3]


def test_publish_for_unknown_tariff(client):
    response = client.post("/api/v1/tariffs/999/versions", json=version_body())

    assert response.status_code == 404
    assert client.get("/api/v1/tariffs/999/versions").status_code == 404


def test_negative_price_rejected(client):
    tariff_id = create_tariff(client)

    response = client.post(
        f"/api/v1/tariffs/{tariff_id}/versions", json=version_body(price_per_ms="-0.1")
    )

    assert response.status_code == 422


def test_missing_price_rejected(client):
    tariff_id = create_tariff(client)
    body = version_body()
    del body["price_per_call"]

    response = client.post(f"/api/v1/tariffs/{tariff_id}/versions", json=body)

    assert response.status_code == 422


def test_version_in_the_past_rejected(client):
    tariff_id = create_tariff(client)

    response = client.post(
        f"/api/v1/tariffs/{tariff_id}/versions", json=version_body(valid_from=future(-1))
    )

    assert response.status_code == 422
    assert len(client.get(f"/api/v1/tariffs/{tariff_id}/versions").json()) == 1


def test_version_not_after_latest_rejected(client):
    tariff_id = create_tariff(client, valid_from="2100-01-01T00:00:00Z")

    response = client.post(
        f"/api/v1/tariffs/{tariff_id}/versions", json=version_body(valid_from=future(1))
    )

    assert response.status_code == 409
    assert len(client.get(f"/api/v1/tariffs/{tariff_id}/versions").json()) == 1


def test_repeated_publication_rejected(client):
    tariff_id = create_tariff(client)
    body = version_body()
    client.post(f"/api/v1/tariffs/{tariff_id}/versions", json=body)

    response = client.post(f"/api/v1/tariffs/{tariff_id}/versions", json=body)

    assert response.status_code == 409
    assert len(client.get(f"/api/v1/tariffs/{tariff_id}/versions").json()) == 2
