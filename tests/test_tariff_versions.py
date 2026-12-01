from decimal import Decimal

import pytest
from sqlalchemy import update

from app.core.database import get_db
from app.main import app
from app.models import TariffVersion
from app.services.tariff_versions import TariffHashMismatch, verify_params_hash
from tests.test_api import make_event


def test_intact_version_passes_check(client, function_id, db_rows):
    verify_params_hash(db_rows(TariffVersion)[0])


def test_changed_price_fails_check(client, function_id, db_rows):
    version = db_rows(TariffVersion)[0]
    version.price_per_ms = Decimal("0.5")

    with pytest.raises(TariffHashMismatch):
        verify_params_hash(version)


def test_cost_is_refused_for_tampered_version(client, function_id):
    client.post("/api/v1/metrics", json=make_event(function_id))
    db = next(app.dependency_overrides[get_db]())
    db.execute(update(TariffVersion).values(price_per_ms=Decimal("0.5")))
    db.commit()
    db.close()

    response = client.get(f"/api/v1/billing/functions/{function_id}/cost")

    assert response.status_code == 500
    assert response.json() == {"detail": "Tariff version integrity check failed"}
