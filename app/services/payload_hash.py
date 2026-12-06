import hashlib
import json
from datetime import datetime

from app.core.time import to_utc

HASH_VERSION = 2


def payload_hash(
    function_id: int,
    occurred_at: datetime,
    duration_ms: int,
    memory_mb: int,
    is_cold_start: bool,
    extra_metrics: dict,
) -> str:
    moment = to_utc(occurred_at)
    payload = {
        "function_id": function_id,
        "occurred_at": f"{moment:%Y-%m-%dT%H:%M:%S}.{moment.microsecond // 1000:03d}Z",
        "duration_ms": duration_ms,
        "memory_mb": memory_mb,
        "is_cold_start": is_cold_start,
        "extra_metrics": extra_metrics,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
