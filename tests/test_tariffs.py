from datetime import UTC, datetime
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
