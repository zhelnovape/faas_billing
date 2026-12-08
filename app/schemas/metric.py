from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.time import UtcDatetime

MAX_ID = 2**63 - 1
MAX_DURATION_MS = 86_400_000
MAX_MEMORY_MB = 1_048_576
MAX_METRIC_VALUE = 1e12

MetricName = Annotated[str, StringConstraints(min_length=1, max_length=64)]
MetricValue = Annotated[float, Field(ge=0, le=MAX_METRIC_VALUE, allow_inf_nan=False)]


class MetricCreate(BaseModel):
    event_id: str = Field(min_length=1, max_length=128)
    function_id: int = Field(le=MAX_ID)
    occurred_at: UtcDatetime
    duration_ms: int = Field(
        ge=0, le=MAX_DURATION_MS, description="Длительность вызова, мс (не больше 24 часов)"
    )
    memory_mb: int = Field(gt=0, le=MAX_MEMORY_MB, description="Память вызова, МБ (не больше 1 ТБ)")
    is_cold_start: bool = False
    extra_metrics: dict[MetricName, MetricValue] = Field(
        default_factory=dict,
        max_length=20,
        description="Дополнительные метрики вызова: имя -> число. Одно событие — один вызов",
    )

    @model_validator(mode="before")
    @classmethod
    def reject_calls_count(cls, data):
        if isinstance(data, dict) and "calls_count" in data:
            raise ValueError("calls_count is not supported: one event is one call")
        return data


class MetricRead(MetricCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    received_at: datetime


class MetricBatchCreate(BaseModel):
    events: list[MetricCreate] = Field(min_length=1)


class MetricBatchItem(BaseModel):
    event_id: str
    status: Literal["accepted", "duplicate", "conflict"]


class MetricBatchResult(BaseModel):
    accepted: int
    duplicates: int
    conflicts: int
    results: list[MetricBatchItem]
