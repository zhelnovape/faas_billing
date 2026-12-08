from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.time import to_utc
from app.models import Tariff, TariffVersion
from app.schemas.tariff import (
    TariffCreate,
    TariffRead,
    TariffVersionCreate,
    TariffVersionRead,
)
from app.services.audit import record_audit
from app.services.params_hash import params_hash

router = APIRouter(prefix="/tariffs", tags=["tariffs"])


def record_version_audit(db: Session, version: TariffVersion) -> None:
    record_audit(
        db,
        "TARIFF_VERSION_CREATED",
        "tariff_version",
        version.id,
        {
            "tariff_id": version.tariff_id,
            "version_number": version.version_number,
            "valid_from": version.valid_from.isoformat(),
            "params_hash": version.params_hash,
        },
    )


def to_read(tariff: Tariff, version: TariffVersion) -> TariffRead:
    return TariffRead(
        id=tariff.id,
        name=tariff.name,
        price_per_call=version.price_per_call,
        price_per_ms=version.price_per_ms,
        price_per_gb_second=version.price_per_gb_second,
        cold_start_surcharge=version.cold_start_surcharge,
    )


@router.post("", response_model=TariffRead, status_code=201)
def create_tariff(data: TariffCreate, db: Session = Depends(get_db)):
    tariff = Tariff(name=data.name)
    db.add(tariff)
    db.flush()

    prices = data.model_dump(exclude={"name", "valid_from"})
    version = TariffVersion(
        tariff_id=tariff.id,
        version_number=1,
        valid_from=data.valid_from,
        params_hash=params_hash(**prices),
        **prices,
    )
    db.add(version)
    db.flush()
    record_audit(db, "TARIFF_CREATED", "tariff", tariff.id, {"name": tariff.name})
    record_version_audit(db, version)
    db.commit()
    return to_read(tariff, version)


@router.get("", response_model=list[TariffRead])
def list_tariffs(db: Session = Depends(get_db)):
    current = (
        select(TariffVersion.tariff_id, func.max(TariffVersion.version_number).label("number"))
        .where(TariffVersion.valid_from <= datetime.now(UTC))
        .group_by(TariffVersion.tariff_id)
        .subquery()
    )
    first = (
        select(TariffVersion.tariff_id, func.min(TariffVersion.version_number).label("number"))
        .group_by(TariffVersion.tariff_id)
        .subquery()
    )
    rows = db.execute(
        select(Tariff, TariffVersion)
        .join(first, first.c.tariff_id == Tariff.id)
        .outerjoin(current, current.c.tariff_id == Tariff.id)
        .join(
            TariffVersion,
            and_(
                TariffVersion.tariff_id == Tariff.id,
                TariffVersion.version_number == func.coalesce(current.c.number, first.c.number),
            ),
        )
        .order_by(Tariff.id)
    ).all()
    return [to_read(tariff, version) for tariff, version in rows]


def is_version_unique_violation(error: IntegrityError) -> bool:
    diag = getattr(error.orig, "diag", None)
    name = getattr(diag, "constraint_name", None)
    if name is not None:
        return name.startswith("uq_tariff_version_")
    return "tariff_version.tariff_id" in str(error.orig)


@router.post("/{tariff_id}/versions", response_model=TariffVersionRead, status_code=201)
def publish_version(tariff_id: int, data: TariffVersionCreate, db: Session = Depends(get_db)):
    tariff = db.scalar(select(Tariff).where(Tariff.id == tariff_id).with_for_update())
    if tariff is None:
        raise HTTPException(404, "Tariff not found")

    last = db.scalar(
        select(TariffVersion)
        .where(TariffVersion.tariff_id == tariff_id)
        .order_by(TariffVersion.version_number.desc())
    )
    if last is not None and to_utc(data.valid_from) <= to_utc(last.valid_from):
        raise HTTPException(409, "Version must start after the latest version")
    if data.valid_from < datetime.now(UTC):
        raise HTTPException(422, "Version cannot start in the past")

    prices = data.model_dump(exclude={"valid_from"})
    version = TariffVersion(
        tariff_id=tariff_id,
        version_number=(last.version_number if last else 0) + 1,
        valid_from=data.valid_from,
        params_hash=params_hash(**prices),
        **prices,
    )
    db.add(version)
    try:
        db.flush()
        record_version_audit(db, version)
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if not is_version_unique_violation(error):
            raise
        raise HTTPException(409, "Version already exists") from None
    return version


@router.get("/{tariff_id}/versions", response_model=list[TariffVersionRead])
def list_versions(tariff_id: int, db: Session = Depends(get_db)):
    if db.get(Tariff, tariff_id) is None:
        raise HTTPException(404, "Tariff not found")
    return db.scalars(
        select(TariffVersion)
        .where(TariffVersion.tariff_id == tariff_id)
        .order_by(TariffVersion.version_number)
    ).all()
