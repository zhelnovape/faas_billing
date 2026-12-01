from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.time import UtcDatetime
from app.models import FaasFunction, Metric
from app.schemas.metric import MetricCreate, MetricRead
from app.schemas.stats import FunctionStats
from app.services.metrics import get_stats
from app.services.payload_hash import HASH_VERSION, payload_hash

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.post("", response_model=MetricRead, status_code=201)
def create_metric(data: MetricCreate, db: Session = Depends(get_db)):
    function = db.get(FaasFunction, data.function_id)
    if function is None:
        raise HTTPException(404, "Function not found")
    existing = select(Metric).where(
        Metric.client_id == function.client_id, Metric.event_id == data.event_id
    )
    if db.scalar(existing) is not None:
        raise HTTPException(409, "Event already exists")

    metric = Metric(
        **data.model_dump(),
        client_id=function.client_id,
        payload_hash=payload_hash(
            data.function_id,
            data.occurred_at,
            data.calls_count,
            data.duration_ms,
            data.memory_mb,
            data.is_cold_start,
        ),
        hash_version=HASH_VERSION,
    )
    db.add(metric)
    db.commit()
    db.refresh(metric)
    return metric


@router.get("", response_model=list[MetricRead])
def list_metrics(function_id: int | None = None, db: Session = Depends(get_db)):
    query = select(Metric).order_by(Metric.occurred_at.desc())
    if function_id is not None:
        query = query.where(Metric.function_id == function_id)
    return db.scalars(query).all()


@router.get("/stats", response_model=list[FunctionStats])
def metrics_stats(
    function_id: int | None = None,
    client_id: int | None = None,
    date_from: UtcDatetime | None = None,
    date_to: UtcDatetime | None = None,
    db: Session = Depends(get_db),
):
    return get_stats(db, function_id, client_id, date_from, date_to)
