import hashlib
import json
from datetime import datetime

from app.core.time import to_utc

HASH_VERSION = 1


def payload_hash(
    function_id: int,
    occurred_at: datetime,
    calls_count: int,
    duration_ms: int,
    memory_mb: int,
    is_cold_start: bool,
) -> str:
    moment = to_utc(occurred_at)
    payload = {
        "function_id": function_id,
        "occurred_at": f"{moment:%Y-%m-%dT%H:%M:%S}.{moment.microsecond // 1000:03d}Z",
        "calls_count": calls_count,
        "duration_ms": duration_ms,
        "memory_mb": memory_mb,
        "is_cold_start": is_cold_start,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
