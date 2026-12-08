from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.time import UtcDatetime
from app.models import FaasFunction, Metric, TariffVersion
from app.schemas.billing import CostRead
from app.services.audit import record_audit
from app.services.pricing import calculate_cost, calculate_cost_by_versions
from app.services.tariff_versions import TariffHashMismatch, verify_params_hash

router = APIRouter(prefix="/billing", tags=["billing"])


@router.get("/functions/{function_id}/cost", response_model=CostRead)
def function_cost(
    function_id: int,
    date_from: UtcDatetime | None = None,
    date_to: UtcDatetime | None = None,
    db: Session = Depends(get_db),
):
    function = db.get(FaasFunction, function_id)
    if function is None:
        raise HTTPException(404, "Function not found")

    latest = db.scalar(
        select(TariffVersion)
        .where(TariffVersion.tariff_id == function.tariff_id)
        .order_by(TariffVersion.version_number.desc())
    )
    if latest is None:
        raise HTTPException(404, "Tariff not found")

    query = select(Metric).where(Metric.function_id == function_id)
    if date_from is not None:
        query = query.where(Metric.occurred_at >= date_from)
    if date_to is not None:
        query = query.where(Metric.occurred_at < date_to)
    metrics = db.scalars(query).all()

    by_version = defaultdict(list)
    for metric in metrics:
        by_version[metric.tariff_version_id].append(metric)
    versions = db.scalars(select(TariffVersion).where(TariffVersion.id.in_(list(by_version)))).all()
    try:
        for version in versions:
            verify_params_hash(version)
    except TariffHashMismatch as error:
        db.rollback()
        record_audit(
            db,
            "HASH_MISMATCH",
            "tariff_version",
            error.version_id,
            {
                "function_id": function_id,
                "stored_hash": error.stored_hash,
                "expected_hash": error.expected_hash,
            },
        )
        db.commit()
        raise HTTPException(500, "Tariff version integrity check failed") from None

    if metrics:
        cost = calculate_cost_by_versions([(by_version[v.id], v) for v in versions])
    else:
        cost = calculate_cost([], latest)

    return CostRead(function_id=function_id, tariff_id=function.tariff_id, **cost)
