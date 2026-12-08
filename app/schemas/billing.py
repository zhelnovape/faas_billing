from decimal import Decimal

from pydantic import BaseModel, Field


class CostRead(BaseModel):
    function_id: int
    tariff_id: int
    events_count: int = Field(description="Число событий; одно событие — один вызов")
    billable_duration_ms: int = Field(
        description="Оплачиваемая длительность: сумма max(duration_ms, 100) по событиям"
    )
    gb_seconds: Decimal = Field(description="Оплачиваемые ГБ·с: с учётом минимумов 128 МБ и 100 мс")
    cold_starts: int
    calls_cost: Decimal
    time_cost: Decimal
    resource_cost: Decimal
    cold_start_cost: Decimal
    total_cost: Decimal
