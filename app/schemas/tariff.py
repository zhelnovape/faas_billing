from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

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


class TariffVersionCreate(BaseModel):
    price_per_call: Decimal = Field(ge=0)
    price_per_ms: Decimal = Field(ge=0)
    price_per_gb_second: Decimal = Field(ge=0)
    cold_start_surcharge: Decimal = Field(ge=0)
    valid_from: UtcDatetime = Field(
        description="Начало действия версии: позже последней версии и не в прошлом"
    )


class TariffVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tariff_id: int
    version_number: int
    valid_from: UtcDatetime
    price_per_call: Decimal
    price_per_ms: Decimal
    price_per_gb_second: Decimal
    cold_start_surcharge: Decimal
    params_hash: str
