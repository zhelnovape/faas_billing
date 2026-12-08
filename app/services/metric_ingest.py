from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.time import to_utc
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


def load_versions(db: Session, tariff_ids: set[int]) -> dict[int, list[TariffVersion]]:
    versions = {tariff_id: [] for tariff_id in tariff_ids}
    rows = db.scalars(
        select(TariffVersion)
        .where(TariffVersion.tariff_id.in_(tariff_ids))
        .order_by(TariffVersion.valid_from, TariffVersion.version_number)
    )
    for version in rows:
        versions[version.tariff_id].append(version)
    return versions


def choose_version(versions: list[TariffVersion], occurred_at: datetime) -> TariffVersion:
    if not versions:
        raise TariffVersionNotFound
    suitable = [version for version in versions if to_utc(version.valid_from) <= occurred_at]
    if suitable:
        return suitable[-1]
    return min(versions, key=lambda version: version.version_number)


def get_tariff_version(db: Session, tariff_id: int, occurred_at: datetime) -> TariffVersion:
    return choose_version(load_versions(db, {tariff_id})[tariff_id], occurred_at)


def ingest_metric(db: Session, function: FaasFunction, data: MetricCreate) -> IngestResult:
    tariff_version = get_tariff_version(db, function.tariff_id, data.occurred_at)
    new_hash = payload_hash(
        data.function_id,
        data.occurred_at,
        data.duration_ms,
        data.memory_mb,
        data.is_cold_start,
        data.extra_metrics,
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


def ingest_one_by_one(
    db: Session, functions: dict[int, FaasFunction], events: list[MetricCreate]
) -> list[IngestStatus]:
    return [ingest_metric(db, functions[event.function_id], event).status for event in events]


def find_existing(db: Session, keys: list[tuple[int, str]]) -> dict[tuple[int, str], Metric]:
    event_ids = {}
    for client_id, event_id in keys:
        event_ids.setdefault(client_id, []).append(event_id)
    found = {}
    for client_id, ids in event_ids.items():
        rows = db.scalars(
            select(Metric).where(Metric.client_id == client_id, Metric.event_id.in_(ids))
        )
        for metric in rows:
            found[(client_id, metric.event_id)] = metric
    return found


def ingest_batch(
    db: Session, functions: dict[int, FaasFunction], events: list[MetricCreate]
) -> list[IngestStatus]:
    versions = load_versions(db, {function.tariff_id for function in functions.values()})
    keys = [(functions[event.function_id].client_id, event.event_id) for event in events]
    if len(set(keys)) < len(keys):
        return ingest_one_by_one(db, functions, events)

    existing = find_existing(db, keys)
    statuses = []
    rows = []
    conflicts = []
    for key, event in zip(keys, events, strict=True):
        function = functions[event.function_id]
        version = choose_version(versions[function.tariff_id], event.occurred_at)
        new_hash = payload_hash(
            event.function_id,
            event.occurred_at,
            event.duration_ms,
            event.memory_mb,
            event.is_cold_start,
            event.extra_metrics,
        )
        old = existing.get(key)
        if old is None:
            rows.append(
                {
                    **event.model_dump(),
                    "client_id": key[0],
                    "tariff_version_id": version.id,
                    "payload_hash": new_hash,
                    "hash_version": HASH_VERSION,
                }
            )
            statuses.append(IngestStatus.ACCEPTED)
        elif old.payload_hash == new_hash:
            statuses.append(IngestStatus.DUPLICATE)
        else:
            conflicts.append((old, new_hash))
            statuses.append(IngestStatus.CONFLICT)

    if rows:
        try:
            with db.begin_nested():
                db.execute(insert(Metric), rows)
        except IntegrityError as error:
            if not is_event_unique_violation(error):
                raise
            return ingest_one_by_one(db, functions, events)
    for old, new_hash in conflicts:
        record_audit(
            db,
            "EVENT_CONFLICT",
            "metric",
            old.id,
            {
                "client_id": old.client_id,
                "event_id": old.event_id,
                "stored_hash": old.payload_hash,
                "received_hash": new_hash,
            },
        )
    return statuses
