import hashlib
import json
from decimal import ROUND_HALF_UP, Decimal

PRICE_SCALE = Decimal("0.000000001")


def format_price(value: Decimal) -> str:
    return str(Decimal(value).quantize(PRICE_SCALE, rounding=ROUND_HALF_UP))


def params_hash(
    price_per_call: Decimal,
    price_per_ms: Decimal,
    price_per_gb_second: Decimal,
    cold_start_surcharge: Decimal,
) -> str:
    payload = {
        "price_per_call": format_price(price_per_call),
        "price_per_ms": format_price(price_per_ms),
        "price_per_gb_second": format_price(price_per_gb_second),
        "cold_start_surcharge": format_price(cold_start_surcharge),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
