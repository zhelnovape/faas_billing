import hashlib
from decimal import Decimal

from app.services.params_hash import params_hash


def make_hash(**changes):
    values = {
        "price_per_call": Decimal("0.01"),
        "price_per_ms": Decimal("0.001"),
        "price_per_gb_second": Decimal("0.002"),
        "cold_start_surcharge": Decimal("0.05"),
    }
    values.update(changes)
    return params_hash(**values)


def test_known_vector():
    canonical = (
        '{"cold_start_surcharge":"0.050000000","price_per_call":"0.010000000",'
        '"price_per_gb_second":"0.002000000","price_per_ms":"0.001000000"}'
    )

    assert make_hash() == hashlib.sha256(canonical.encode()).hexdigest()


def test_equal_values_in_different_notation_give_same_hash():
    assert make_hash(price_per_call=Decimal("0.0100")) == make_hash()
    assert make_hash(price_per_call=Decimal("1E-2")) == make_hash()
    assert make_hash(price_per_ms=Decimal("0.0010000004")) == make_hash()


def test_each_price_changes_hash():
    base = make_hash()

    assert make_hash(price_per_call=Decimal("0.02")) != base
    assert make_hash(price_per_ms=Decimal("0.002")) != base
    assert make_hash(price_per_gb_second=Decimal("0.003")) != base
    assert make_hash(cold_start_surcharge=Decimal("0.06")) != base
