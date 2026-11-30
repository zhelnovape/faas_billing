from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class MetricCreate(BaseModel):
    event_id: str = Field(min_length=1, max_length=128)
    function_id: int
    occurred_at: datetime
    duration_ms: int = Field(
        ge=0,
        description="Длительность события целиком, мс. Не умножается на calls_count",
    )
    memory_mb: int = Field(gt=0, description="Память события, МБ")
    is_cold_start: bool = False
    calls_count: int = Field(
        default=1,
        ge=1,
        description="Число вызовов в событии. Влияет на плату за вызовы и статистику вызовов",
    )


class MetricRead(MetricCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    received_at: datetime
