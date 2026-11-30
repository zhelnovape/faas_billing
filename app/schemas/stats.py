from decimal import Decimal

from pydantic import BaseModel, Field


class FunctionStats(BaseModel):
    function_id: int
    events_count: int
    calls_count: int = Field(description="Сумма calls_count событий")
    total_duration_ms: int = Field(
        description="Сумма duration_ms событий, без умножения на calls_count"
    )
    avg_duration_ms: float
    avg_memory_mb: float
    max_memory_mb: int
    gb_seconds: Decimal = Field(
        description="ГБ·с по memory_mb и duration_ms событий, без минимумов"
    )
    cold_starts: int
