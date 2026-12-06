from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Context, Decimal, localcontext

from app.models import Metric, TariffVersion

MIN_DURATION_MS = 100
MIN_MEMORY_MB = 128
MB_MS_PER_GB_SECOND = 1024 * 1000
PRECISION = Decimal("0.000001")
CALC_CONTEXT = Context(prec=60)


@dataclass(frozen=True)
class EventUsage:
    duration_ms: int
    memory_mb: int
    is_cold_start: bool
    extra_metrics: dict = field(default_factory=dict)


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


def calls_rule(events: list[EventUsage], prices: Prices) -> dict:
    calls = len(events)
    with localcontext(CALC_CONTEXT):
        cost = round_money(calls * prices.price_per_call)
    return {"events_count": calls, "calls_cost": cost}


def time_rule(events: list[EventUsage], prices: Prices) -> dict:
    duration = sum(billable_duration(event.duration_ms) for event in events)
    with localcontext(CALC_CONTEXT):
        cost = round_money(duration * prices.price_per_ms)
    return {"billable_duration_ms": duration, "time_cost": cost}


def resource_rule(events: list[EventUsage], prices: Prices) -> dict:
    mb_ms = sum(
        billable_memory(event.memory_mb) * billable_duration(event.duration_ms) for event in events
    )
    resources = mb_ms_to_gb_seconds(mb_ms)
    with localcontext(CALC_CONTEXT):
        cost = round_money(resources * prices.price_per_gb_second)
    return {"gb_seconds": resources, "resource_cost": cost}


def cold_start_rule(events: list[EventUsage], prices: Prices) -> dict:
    cold_starts = sum(1 for event in events if event.is_cold_start)
    with localcontext(CALC_CONTEXT):
        cost = round_money(cold_starts * prices.cold_start_surcharge)
    return {"cold_starts": cold_starts, "cold_start_cost": cost}


RULES = (calls_rule, time_rule, resource_rule, cold_start_rule)


def price_events(events: Iterable[EventUsage], prices: Prices) -> dict:
    events = list(events)
    result = {}
    for rule in RULES:
        result.update(rule(events, prices))
    result["total_cost"] = sum(
        (value for key, value in result.items() if key.endswith("_cost")), Decimal(0)
    )
    return result


def calculate_cost(metrics: list[Metric], tariff: TariffVersion) -> dict:
    events = (
        EventUsage(m.duration_ms, m.memory_mb, m.is_cold_start, m.extra_metrics or {})
        for m in metrics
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
