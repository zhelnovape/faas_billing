import hashlib
from datetime import UTC, datetime, timedelta, timezone

from app.schemas.metric import MetricCreate
from app.services.payload_hash import payload_hash

MOMENT = datetime(2026, 11, 1, 10, 0, 0, tzinfo=UTC)


def make_hash(**changes):
    values = {
        "function_id": 1,
        "occurred_at": MOMENT,
        "duration_ms": 1000,
        "memory_mb": 1024,
        "is_cold_start": False,
        "extra_metrics": {},
    }
    values.update(changes)
    return payload_hash(**values)


def test_known_vector():
    canonical = (
        '{"duration_ms":1000,"extra_metrics":{},"function_id":1,"is_cold_start":false,'
        '"memory_mb":1024,"occurred_at":"2026-11-01T10:00:00.000Z"}'
    )

    assert make_hash() == hashlib.sha256(canonical.encode()).hexdigest()
    assert len(make_hash()) == 64


def test_microseconds_are_truncated_to_milliseconds():
    base = MOMENT.replace(microsecond=123000)

    assert make_hash(occurred_at=base.replace(microsecond=123999)) == make_hash(occurred_at=base)
    assert make_hash(occurred_at=base.replace(microsecond=124000)) != make_hash(occurred_at=base)


def test_equal_instants_in_different_zones_and_naive_utc():
    other_zone = MOMENT.astimezone(timezone(timedelta(hours=3)))

    assert make_hash(occurred_at=other_zone) == make_hash()
    assert make_hash(occurred_at=MOMENT.replace(tzinfo=None)) == make_hash()


def test_each_significant_field_changes_hash():
    base = make_hash()

    assert make_hash(function_id=2) != base
    assert make_hash(extra_metrics={"gpu_ms": 5.0}) != base
    assert make_hash(duration_ms=1001) != base
    assert make_hash(memory_mb=512) != base
    assert make_hash(is_cold_start=True) != base


def test_defaults_give_same_hash_as_explicit_values():
    short = MetricCreate(
        event_id="a", function_id=1, occurred_at=MOMENT, duration_ms=1000, memory_mb=1024
    )
    full = MetricCreate(
        event_id="b",
        function_id=1,
        occurred_at=MOMENT,
        duration_ms=1000,
        memory_mb=1024,
        is_cold_start=False,
        extra_metrics={},
    )
    values = ("function_id", "occurred_at", "duration_ms", "memory_mb")

    def hash_of(data):
        return payload_hash(
            *(getattr(data, name) for name in values), data.is_cold_start, data.extra_metrics
        )

    assert hash_of(short) == hash_of(full)


def test_extra_metrics_key_order_does_not_change_hash():
    first = make_hash(extra_metrics={"a": 1.0, "b": 2.0})
    second = make_hash(extra_metrics={"b": 2.0, "a": 1.0})

    assert first == second
