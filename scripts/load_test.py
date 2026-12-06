import argparse
import statistics
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx


def prepare(base_url):
    with httpx.Client(base_url=base_url) as http:
        client_id = http.post("/api/v1/clients", json={"name": "load"}).json()["id"]
        tariff = {"name": "load", "price_per_call": "0.01", "price_per_ms": "0.001"}
        tariff_id = http.post("/api/v1/tariffs", json=tariff).json()["id"]
        function = {"client_id": client_id, "tariff_id": tariff_id, "name": "load"}
        return http.post("/api/v1/functions", json=function).json()["id"]


def make_batch(function_id, size, run_id, number):
    return {
        "events": [
            {
                "event_id": f"{run_id}-{number}-{i}",
                "function_id": function_id,
                "occurred_at": "2026-11-01T10:00:00Z",
                "duration_ms": 100 + i,
                "memory_mb": 256,
                "extra_metrics": {"bytes_out": i},
            }
            for i in range(size)
        ]
    }


def send(base_url, body):
    started = time.perf_counter()
    try:
        response = httpx.post(f"{base_url}/api/v1/metrics/batch", json=body, timeout=60)
        status = response.status_code
    except httpx.HTTPError as error:
        status = type(error).__name__
    return status, time.perf_counter() - started


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8001")
    parser.add_argument("--requests", type=int, default=50)
    parser.add_argument("--batch", type=int, default=1000)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    function_id = prepare(args.url)
    run_id = uuid.uuid4().hex[:8]
    bodies = [make_batch(function_id, args.batch, run_id, n) for n in range(args.requests)]

    started = time.perf_counter()
    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(lambda body: send(args.url, body), bodies))
    total = time.perf_counter() - started

    times = sorted(duration for _, duration in results)
    codes = {}
    for status, _ in results:
        codes[status] = codes.get(status, 0) + 1
    ok_events = codes.get(200, 0) * args.batch
    print(f"запросов: {args.requests}, событий в запросе: {args.batch}, потоков: {args.workers}")
    print(f"коды ответов: {codes}")
    print(f"время: {total:.1f} с, принято событий: {ok_events}, {ok_events / total:.0f} событий/с")
    print(
        f"задержка запроса, с: p50={statistics.median(times):.2f} "
        f"p95={times[int(len(times) * 0.95) - 1]:.2f} max={times[-1]:.2f}"
    )


if __name__ == "__main__":
    main()
