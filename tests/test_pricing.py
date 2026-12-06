from decimal import Decimal

from app.models import Metric, TariffVersion
from app.services import pricing
from app.services.pricing import (
    EventUsage,
    Prices,
    calculate_cost,
    calculate_cost_by_versions,
    calls_rule,
    cold_start_rule,
    gb_seconds,
    mb_ms_to_gb_seconds,
    price_events,
    resource_rule,
    time_rule,
)

TARIFF = TariffVersion(
    price_per_call=Decimal("0.01"),
    price_per_ms=Decimal("0.001"),
    price_per_gb_second=Decimal("0.002"),
    cold_start_surcharge=Decimal("0.05"),
)


def make_metric(duration_ms, memory_mb, is_cold_start=False):
    return Metric(duration_ms=duration_ms, memory_mb=memory_mb, is_cold_start=is_cold_start)


def test_cost_breakdown():
    cost = calculate_cost([make_metric(1000, 1024, is_cold_start=True)], TARIFF)

    assert cost["calls_cost"] == Decimal("0.010000")
    assert cost["time_cost"] == Decimal("1.000000")
    assert cost["resource_cost"] == Decimal("0.002000")
    assert cost["cold_start_cost"] == Decimal("0.050000")
    assert cost["total_cost"] == Decimal("1.062000")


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
    events = [EventUsage(1000, 256, True), EventUsage(50, 64, False)]

    cost = price_events(events, PRICES)

    assert cost["events_count"] == 2
    assert cost["billable_duration_ms"] == 1100
    assert cost["gb_seconds"] == Decimal("0.2625")
    assert cost["cold_starts"] == 1
    assert cost["calls_cost"] == Decimal("0.020000")
    assert cost["time_cost"] == Decimal("1.100000")
    assert cost["resource_cost"] == Decimal("0.000525")
    assert cost["cold_start_cost"] == Decimal("0.050000")
    assert cost["total_cost"] == Decimal("1.170525")


def test_gb_seconds_is_exact_for_large_values():
    assert mb_ms_to_gb_seconds(10**30) == Decimal(10**30) / Decimal(1024000)
    assert mb_ms_to_gb_seconds(1024000) == 1
    assert gb_seconds(1024, 1000) == 1


def only_prices(**kwargs):
    values = {
        "price_per_call": Decimal(0),
        "price_per_ms": Decimal(0),
        "price_per_gb_second": Decimal(0),
        "cold_start_surcharge": Decimal(0),
    }
    values.update(kwargs)
    return Prices(**values)


def test_rounding_exactly_half_goes_up():
    prices = only_prices(price_per_call=Decimal("0.0000005"))

    assert price_events([EventUsage(100, 128, False)], prices)["calls_cost"] == Decimal("0.000001")
    assert price_events([EventUsage(100, 128, False)] * 3, prices)["calls_cost"] == Decimal(
        "0.000002"
    )


def test_rounding_below_half_goes_down():
    prices = only_prices(price_per_call=Decimal("0.0000004"))

    assert price_events([EventUsage(100, 128, False)], prices)["calls_cost"] == 0


def test_total_is_sum_of_rounded_items():
    prices = only_prices(price_per_call=Decimal("0.0000004"), price_per_ms=Decimal("0.000000004"))

    cost = price_events([EventUsage(100, 128, False)], prices)

    assert cost["calls_cost"] == 0
    assert cost["time_cost"] == 0
    assert cost["total_cost"] == 0


def test_quantities_are_not_rounded():
    cost = price_events([EventUsage(333, 129, False)], only_prices())

    assert cost["gb_seconds"] == Decimal(129 * 333) / Decimal(1024000)
    assert cost["billable_duration_ms"] == 333


def test_each_event_is_one_call():
    prices = only_prices(
        price_per_call=Decimal("0.01"),
        price_per_ms=Decimal("0.001"),
        price_per_gb_second=Decimal("0.002"),
    )

    cost = price_events([EventUsage(1000, 1024, False)] * 5, prices)

    assert cost["events_count"] == 5
    assert cost["billable_duration_ms"] == 5000
    assert cost["gb_seconds"] == 5
    assert cost["calls_cost"] == Decimal("0.050000")
    assert cost["time_cost"] == Decimal("5.000000")
    assert cost["resource_cost"] == Decimal("0.010000")


def test_zero_duration_and_one_megabyte_use_minimums():
    cost = price_events([EventUsage(0, 1, False)], only_prices())

    assert cost["billable_duration_ms"] == 100
    assert cost["gb_seconds"] == Decimal("0.0125")


def test_values_at_minimum_boundaries_are_unchanged():
    cost = price_events([EventUsage(100, 128, False)], only_prices())

    assert cost["billable_duration_ms"] == 100
    assert cost["gb_seconds"] == Decimal("0.0125")


def test_large_sums_are_exact():
    prices = only_prices(price_per_call=Decimal("999999999.999999999"))

    cost = price_events([EventUsage(100, 128, False)] * 10**6, prices)

    assert cost["calls_cost"] == Decimal("999999999999999.999000")
    assert cost["total_cost"] == Decimal("999999999999999.999000")


def test_actual_and_billable_gb_seconds_differ():
    assert gb_seconds(64, 50) == Decimal("0.003125")
    assert price_events([EventUsage(50, 64, False)], only_prices())["gb_seconds"] == Decimal(
        "0.0125"
    )


def make_tariff_version(price_per_call):
    return TariffVersion(
        price_per_call=Decimal(price_per_call),
        price_per_ms=Decimal(0),
        price_per_gb_second=Decimal(0),
        cold_start_surcharge=Decimal(0),
    )


def test_cost_by_versions_sums_each_version_with_its_prices():
    groups = [
        ([make_metric(100, 128), make_metric(100, 128)], make_tariff_version("0.01")),
        ([make_metric(100, 128, is_cold_start=True)], make_tariff_version("0.02")),
    ]

    cost = calculate_cost_by_versions(groups)

    assert cost["events_count"] == 3
    assert cost["billable_duration_ms"] == 300
    assert cost["gb_seconds"] == Decimal("0.0375")
    assert cost["cold_starts"] == 1
    assert cost["calls_cost"] == Decimal("0.040000")
    assert cost["total_cost"] == Decimal("0.040000")


def test_cost_by_versions_adds_rounded_items():
    groups = [
        ([make_metric(100, 128)], make_tariff_version("0.0000005")),
        ([make_metric(100, 128)], make_tariff_version("0.0000005")),
    ]

    assert calculate_cost_by_versions(groups)["calls_cost"] == Decimal("0.000002")


def test_cost_by_single_version_equals_plain_cost():
    metrics = [make_metric(1000, 1024, is_cold_start=True)]

    assert calculate_cost_by_versions([(metrics, TARIFF)]) == calculate_cost(metrics, TARIFF)


def test_each_rule_is_independent():
    events = [EventUsage(1000, 256, True), EventUsage(50, 64, False)]

    assert calls_rule(events, PRICES) == {"events_count": 2, "calls_cost": Decimal("0.020000")}
    assert time_rule(events, PRICES) == {
        "billable_duration_ms": 1100,
        "time_cost": Decimal("1.100000"),
    }
    assert resource_rule(events, PRICES)["resource_cost"] == Decimal("0.000525")
    assert cold_start_rule(events, PRICES) == {
        "cold_starts": 1,
        "cold_start_cost": Decimal("0.050000"),
    }


def test_new_rule_is_added_to_total(monkeypatch):
    def extra_rule(events, prices):
        return {"extra_cost": Decimal("1.5")}

    monkeypatch.setattr(pricing, "RULES", (*pricing.RULES, extra_rule))

    cost = price_events([EventUsage(100, 128, False)], only_prices())

    assert cost["extra_cost"] == Decimal("1.5")
    assert cost["total_cost"] == Decimal("1.5")
