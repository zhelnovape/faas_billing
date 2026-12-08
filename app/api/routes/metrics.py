from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.time import UtcDatetime
from app.models import FaasFunction, Metric
from app.schemas.metric import (
    MetricBatchCreate,
    MetricBatchItem,
    MetricBatchResult,
    MetricCreate,
    MetricRead,
)
from app.schemas.stats import FunctionStats
from app.services.metric_ingest import (
    IngestStatus,
    TariffVersionNotFound,
    ingest_batch,
    ingest_metric,
)
from app.services.metrics import get_stats

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.post("", response_model=MetricRead, status_code=201)
def create_metric(data: MetricCreate, db: Session = Depends(get_db)):
    function = db.get(FaasFunction, data.function_id)
    if function is None:
        raise HTTPException(404, "Function not found")
    try:
        result = ingest_metric(db, function, data)
    except TariffVersionNotFound:
        raise HTTPException(404, "Tariff not found") from None
    if result.status == IngestStatus.CONFLICT:
        db.commit()
    if result.status != IngestStatus.ACCEPTED:
        raise HTTPException(409, "Event already exists")
    db.commit()
    db.refresh(result.metric)
    return result.metric


@router.post("/batch", response_model=MetricBatchResult)
def create_metrics_batch(data: MetricBatchCreate, db: Session = Depends(get_db)):
    if len(data.events) > get_settings().max_batch_size:
        raise HTTPException(413, "Too many events in batch")
    functions = {}
    for event in data.events:
        if event.function_id not in functions:
            function = db.get(FaasFunction, event.function_id)
            if function is None:
                raise HTTPException(404, "Function not found")
            functions[event.function_id] = function

    try:
        statuses = ingest_batch(db, functions, data.events)
    except TariffVersionNotFound:
        db.rollback()
        raise HTTPException(404, "Tariff not found") from None
    results = [
        MetricBatchItem(event_id=event.event_id, status=status.value)
        for event, status in zip(data.events, statuses, strict=True)
    ]
    db.commit()
    return MetricBatchResult(
        accepted=sum(item.status == "accepted" for item in results),
        duplicates=sum(item.status == "duplicate" for item in results),
        conflicts=sum(item.status == "conflict" for item in results),
        results=results,
    )


@router.get("", response_model=list[MetricRead])
def list_metrics(
    function_id: int | None = None,
    date_from: UtcDatetime | None = None,
    date_to: UtcDatetime | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = select(Metric).order_by(Metric.occurred_at.desc(), Metric.id.desc())
    if function_id is not None:
        query = query.where(Metric.function_id == function_id)
    if date_from is not None:
        query = query.where(Metric.occurred_at >= date_from)
    if date_to is not None:
        query = query.where(Metric.occurred_at < date_to)
    return db.scalars(query.limit(limit).offset(offset)).all()


@router.get("/stats", response_model=list[FunctionStats])
def metrics_stats(
    function_id: int | None = None,
    client_id: int | None = None,
    date_from: UtcDatetime | None = None,
    date_to: UtcDatetime | None = None,
    db: Session = Depends(get_db),
):
    return get_stats(db, function_id, client_id, date_from, date_to)
