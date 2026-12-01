from decimal import Decimal

from pydantic import BaseModel, Field

from app.core.time import EPOCH, UtcDatetime


class TariffBase(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    price_per_call: Decimal = Field(default=Decimal(0), ge=0)
    price_per_ms: Decimal = Field(default=Decimal(0), ge=0)
    price_per_gb_second: Decimal = Field(default=Decimal(0), ge=0)
    cold_start_surcharge: Decimal = Field(default=Decimal(0), ge=0)


class TariffCreate(TariffBase):
    valid_from: UtcDatetime = Field(
        default=EPOCH,
        description="Начало действия первой версии тарифа (по умолчанию 1970-01-01T00:00:00Z)",
    )


class TariffRead(TariffBase):
    id: int
