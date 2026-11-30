from decimal import Decimal

from app.models import Metric, TariffVersion
from app.services.pricing import (
    EventUsage,
    Prices,
    calculate_cost,
    gb_seconds,
    mb_ms_to_gb_seconds,
    price_events,
)

TARIFF = TariffVersion(
    price_per_call=Decimal("0.01"),
    price_per_ms=Decimal("0.001"),
    price_per_gb_second=Decimal("0.002"),
    cold_start_surcharge=Decimal("0.05"),
)


def make_metric(duration_ms, memory_mb, calls_count=1, is_cold_start=False):
    return Metric(
        duration_ms=duration_ms,
        memory_mb=memory_mb,
        calls_count=calls_count,
        is_cold_start=is_cold_start,
    )


def test_cost_breakdown():
    cost = calculate_cost([make_metric(1000, 1024, calls_count=3, is_cold_start=True)], TARIFF)

    assert cost["calls_cost"] == Decimal("0.030000")
    assert cost["time_cost"] == Decimal("1.000000")
    assert cost["resource_cost"] == Decimal("0.002000")
    assert cost["cold_start_cost"] == Decimal("0.050000")
    assert cost["total_cost"] == Decimal("1.082000")


def test_min_duration_and_memory():
    cost = calculate_cost([make_metric(50, 64)], TARIFF)

    assert cost["billable_duration_ms"] == 100
    assert cost["gb_seconds"] == Decimal("0.0125")


def test_small_costs_are_not_lost():
    tariff = TariffVersion(
        price_per_call=Decimal("0.0000002"),
        price_per_ms=Decimal(0),
        price_per_gb_second=Decimal(0),
        cold_start_surcharge=Decimal(0),
    )
    metrics = [make_metric(100, 128) for _ in range(10)]

    assert calculate_cost(metrics, tariff)["calls_cost"] == Decimal("0.000002")


def test_no_metrics_costs_nothing():
    assert calculate_cost([], TARIFF)["total_cost"] == 0


PRICES = Prices(
    price_per_call=Decimal("0.01"),
    price_per_ms=Decimal("0.001"),
    price_per_gb_second=Decimal("0.002"),
    cold_start_surcharge=Decimal("0.05"),
)


def test_price_events_without_orm_objects():
    events = [EventUsage(2, 1000, 256, True), EventUsage(1, 50, 64, False)]

    cost = price_events(events, PRICES)

    assert cost["calls_count"] == 3
    assert cost["billable_duration_ms"] == 1100
    assert cost["gb_seconds"] == Decimal("0.2625")
    assert cost["cold_starts"] == 1
    assert cost["calls_cost"] == Decimal("0.030000")
    assert cost["time_cost"] == Decimal("1.100000")
    assert cost["resource_cost"] == Decimal("0.000525")
    assert cost["cold_start_cost"] == Decimal("0.050000")
    assert cost["total_cost"] == Decimal("1.180525")


def test_gb_seconds_is_exact_for_large_values():
    assert mb_ms_to_gb_seconds(10**30) == Decimal(10**30) / Decimal(1024000)
    assert mb_ms_to_gb_seconds(1024000) == 1
    assert gb_seconds(1024, 1000) == 1
