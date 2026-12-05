from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import FaasFunction, Metric, TariffVersion
from app.schemas.metric import MetricCreate
from app.services.audit import record_audit
from app.services.payload_hash import HASH_VERSION, payload_hash

EVENT_UNIQUE_CONSTRAINT = "uq_metric_client_id_event_id"


class TariffVersionNotFound(Exception):
    pass


class IngestStatus(StrEnum):
    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"
    CONFLICT = "conflict"


@dataclass(frozen=True)
class IngestResult:
    status: IngestStatus
    metric: Metric


def is_event_unique_violation(error: IntegrityError) -> bool:
    diag = getattr(error.orig, "diag", None)
    constraint_name = getattr(diag, "constraint_name", None)
    if constraint_name is not None:
        return constraint_name == EVENT_UNIQUE_CONSTRAINT
    message = str(error.orig)
    return "metric.client_id" in message and "metric.event_id" in message


def get_tariff_version(db: Session, tariff_id: int, occurred_at: datetime) -> TariffVersion:
    version = db.scalar(
        select(TariffVersion)
        .where(TariffVersion.tariff_id == tariff_id, TariffVersion.valid_from <= occurred_at)
        .order_by(TariffVersion.valid_from.desc())
    )
    if version is None:
        version = db.scalar(
            select(TariffVersion)
            .where(TariffVersion.tariff_id == tariff_id)
            .order_by(TariffVersion.version_number)
        )
    if version is None:
        raise TariffVersionNotFound(tariff_id)
    return version


def ingest_metric(db: Session, function: FaasFunction, data: MetricCreate) -> IngestResult:
    tariff_version = get_tariff_version(db, function.tariff_id, data.occurred_at)
    new_hash = payload_hash(
        data.function_id,
        data.occurred_at,
        data.calls_count,
        data.duration_ms,
        data.memory_mb,
        data.is_cold_start,
    )
    metric = Metric(
        **data.model_dump(),
        client_id=function.client_id,
        tariff_version_id=tariff_version.id,
        payload_hash=new_hash,
        hash_version=HASH_VERSION,
    )
    try:
        with db.begin_nested():
            db.add(metric)
            db.flush()
    except IntegrityError as error:
        if not is_event_unique_violation(error):
            raise
        existing = db.scalar(
            select(Metric).where(
                Metric.client_id == function.client_id, Metric.event_id == data.event_id
            )
        )
        if existing is None:
            raise
        if existing.payload_hash == new_hash:
            return IngestResult(IngestStatus.DUPLICATE, existing)
        record_audit(
            db,
            "EVENT_CONFLICT",
            "metric",
            existing.id,
            {
                "client_id": function.client_id,
                "event_id": data.event_id,
                "stored_hash": existing.payload_hash,
                "received_hash": new_hash,
            },
        )
        return IngestResult(IngestStatus.CONFLICT, existing)
    return IngestResult(IngestStatus.ACCEPTED, metric)
