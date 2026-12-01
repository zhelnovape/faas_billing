from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Tariff, TariffVersion
from app.schemas.tariff import TariffCreate, TariffRead
from app.services.params_hash import params_hash

router = APIRouter(prefix="/tariffs", tags=["tariffs"])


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
