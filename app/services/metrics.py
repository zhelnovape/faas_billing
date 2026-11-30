from datetime import datetime

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import FaasFunction, Metric
from app.services.pricing import (
    MIN_DURATION_MS,
    MIN_MEMORY_MB,
    mb_ms_to_gb_seconds,
)

BILLABLE_DURATION = case(
    (Metric.duration_ms < MIN_DURATION_MS, MIN_DURATION_MS), else_=Metric.duration_ms
)
BILLABLE_MEMORY = case((Metric.memory_mb < MIN_MEMORY_MB, MIN_MEMORY_MB), else_=Metric.memory_mb)


def get_stats(
    db: Session,
    function_id: int | None = None,
    client_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> list[dict]:
    query = (
        select(
            Metric.function_id,
            func.count(Metric.id).label("events_count"),
            func.sum(Metric.calls_count).label("calls_count"),
            func.sum(Metric.duration_ms).label("total_duration_ms"),
            func.avg(Metric.duration_ms).label("avg_duration_ms"),
            func.avg(Metric.memory_mb).label("avg_memory_mb"),
            func.max(Metric.memory_mb).label("max_memory_mb"),
            func.sum(Metric.memory_mb * Metric.duration_ms).label("mb_ms"),
            func.sum(case((Metric.is_cold_start, 1), else_=0)).label("cold_starts"),
            func.sum(BILLABLE_DURATION).label("billable_duration_ms"),
            func.sum(BILLABLE_MEMORY * BILLABLE_DURATION).label("billable_mb_ms"),
        )
        .join(FaasFunction, FaasFunction.id == Metric.function_id)
        .group_by(Metric.function_id)
        .order_by(Metric.function_id)
    )
    if function_id is not None:
        query = query.where(Metric.function_id == function_id)
    if client_id is not None:
        query = query.where(FaasFunction.client_id == client_id)
    if date_from is not None:
        query = query.where(Metric.occurred_at >= date_from)
    if date_to is not None:
        query = query.where(Metric.occurred_at < date_to)

    result = []
    for row in db.execute(query).mappings():
        item = dict(row)
        item["gb_seconds"] = mb_ms_to_gb_seconds(item.pop("mb_ms"))
        item["billable_gb_seconds"] = mb_ms_to_gb_seconds(item.pop("billable_mb_ms"))
        result.append(item)
    return result
