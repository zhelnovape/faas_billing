from datetime import datetime
from decimal import Decimal

from sqlalchemy import CHAR, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, BigIntPK


class Tariff(Base):
    __tablename__ = "tariff"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    name: Mapped[str] = mapped_column(String(255))


class TariffVersion(Base):
    __tablename__ = "tariff_version"
    __table_args__ = (
        UniqueConstraint(
            "tariff_id", "version_number", name="uq_tariff_version_tariff_id_version_number"
        ),
        UniqueConstraint("tariff_id", "valid_from", name="uq_tariff_version_tariff_id_valid_from"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tariff_id: Mapped[int] = mapped_column(ForeignKey("tariff.id"))
    version_number: Mapped[int] = mapped_column(Integer, default=1)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    price_per_call: Mapped[Decimal] = mapped_column(Numeric(18, 9), default=0)
    price_per_ms: Mapped[Decimal] = mapped_column(Numeric(18, 9), default=0)
    price_per_gb_second: Mapped[Decimal] = mapped_column(Numeric(18, 9), default=0)
    cold_start_surcharge: Mapped[Decimal] = mapped_column(Numeric(18, 9), default=0)
    params_hash: Mapped[str] = mapped_column(CHAR(64))
