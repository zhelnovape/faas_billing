from datetime import UTC, datetime

from app.core.time import EPOCH
from app.models import TariffVersion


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
