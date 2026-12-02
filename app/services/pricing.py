from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Context, Decimal, localcontext

from app.models import Metric, TariffVersion

MIN_DURATION_MS = 100
MIN_MEMORY_MB = 128
MB_MS_PER_GB_SECOND = 1024 * 1000
PRECISION = Decimal("0.000001")
CALC_CONTEXT = Context(prec=60)


@dataclass(frozen=True)
class EventUsage:
    calls_count: int
    duration_ms: int
    memory_mb: int
    is_cold_start: bool


@dataclass(frozen=True)
class Prices:
    price_per_call: Decimal
    price_per_ms: Decimal
    price_per_gb_second: Decimal
    cold_start_surcharge: Decimal


def billable_duration(duration_ms: int) -> int:
    return max(duration_ms, MIN_DURATION_MS)


def billable_memory(memory_mb: int) -> int:
    return max(memory_mb, MIN_MEMORY_MB)


def mb_ms_to_gb_seconds(mb_ms: int) -> Decimal:
    with localcontext(CALC_CONTEXT):
        return Decimal(mb_ms) / MB_MS_PER_GB_SECOND


def gb_seconds(memory_mb: int, duration_ms: int) -> Decimal:
    return mb_ms_to_gb_seconds(memory_mb * duration_ms)


def round_money(value: Decimal) -> Decimal:
    return value.quantize(PRECISION, rounding=ROUND_HALF_UP)


def price_events(events: Iterable[EventUsage], prices: Prices) -> dict:
    calls = 0
    duration = 0
    mb_ms = 0
    cold_starts = 0

    for event in events:
        event_duration = billable_duration(event.duration_ms)
        calls += event.calls_count
        duration += event_duration
        mb_ms += billable_memory(event.memory_mb) * event_duration
        if event.is_cold_start:
            cold_starts += 1

    resources = mb_ms_to_gb_seconds(mb_ms)
    with localcontext(CALC_CONTEXT):
        calls_cost = round_money(calls * prices.price_per_call)
        time_cost = round_money(duration * prices.price_per_ms)
        resource_cost = round_money(resources * prices.price_per_gb_second)
        cold_start_cost = round_money(cold_starts * prices.cold_start_surcharge)

    return {
        "calls_count": calls,
        "billable_duration_ms": duration,
        "gb_seconds": resources,
        "cold_starts": cold_starts,
        "calls_cost": calls_cost,
        "time_cost": time_cost,
        "resource_cost": resource_cost,
        "cold_start_cost": cold_start_cost,
        "total_cost": calls_cost + time_cost + resource_cost + cold_start_cost,
    }


def calculate_cost(metrics: list[Metric], tariff: TariffVersion) -> dict:
    events = (
        EventUsage(m.calls_count, m.duration_ms, m.memory_mb, m.is_cold_start) for m in metrics
    )
    prices = Prices(
        tariff.price_per_call,
        tariff.price_per_ms,
        tariff.price_per_gb_second,
        tariff.cold_start_surcharge,
    )
    return price_events(events, prices)


def merge_costs(parts: list[dict]) -> dict:
    with localcontext(CALC_CONTEXT):
        return {key: sum((part[key] for part in parts), type(parts[0][key])(0)) for key in parts[0]}


def calculate_cost_by_versions(groups: list[tuple[list[Metric], TariffVersion]]) -> dict:
    return merge_costs([calculate_cost(metrics, version) for metrics, version in groups])
