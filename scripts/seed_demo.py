import argparse
import random
from datetime import UTC, datetime, timedelta

import httpx

CLIENTS = ["ООО Ромашка", "ИП Петров", "АО СеверТех"]

TARIFFS = [
    {
        "name": "Старт",
        "price_per_call": "0.0002",
        "price_per_ms": "0.00001",
        "price_per_gb_second": "0.0166",
        "cold_start_surcharge": "0.01",
    },
    {
        "name": "Бизнес",
        "price_per_call": "0.00015",
        "price_per_ms": "0.000008",
        "price_per_gb_second": "0.014",
        "cold_start_surcharge": "0.005",
    },
    {
        "name": "Корпоративный",
        "price_per_call": "0.0001",
        "price_per_ms": "0.000005",
        "price_per_gb_second": "0.012",
        "cold_start_surcharge": "0",
    },
]

FUNCTIONS = [
    ("resize-image", 0, 0, 512),
    ("send-email", 0, 1, 128),
    ("thumbnail", 1, 0, 256),
    ("pdf-render", 1, 1, 1024),
    ("auth-check", 2, 2, 128),
    ("report-export", 2, 2, 2048),
]


def make_events(functions, days, count):
    now = datetime.now(UTC)
    events = []
    for i in range(count):
        function_id, memory = random.choice(functions)
        occurred = now - timedelta(minutes=random.randint(1, days * 24 * 60))
        event = {
            "event_id": f"demo-{i:05d}",
            "function_id": function_id,
            "occurred_at": occurred.isoformat(),
            "duration_ms": random.randint(20, 1500),
            "memory_mb": memory,
            "is_cold_start": random.random() < 0.1,
        }
        if i % 5 == 0:
            event["extra_metrics"] = {"cpu_ms": random.randint(1, 900)}
        events.append(event)
    return events


def post(http, path, body):
    response = http.post(path, json=body)
    response.raise_for_status()
    return response.json()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--events", type=int, default=600)
    parser.add_argument("--days", type=int, default=45)
    args = parser.parse_args()
    random.seed(1)

    with httpx.Client(base_url=f"{args.url}/api/v1", timeout=60) as http:
        if http.get("/clients").json():
            print("В базе уже есть клиенты, демо-данные не загружены")
            return

        client_ids = [post(http, "/clients", {"name": name})["id"] for name in CLIENTS]
        tariff_ids = [post(http, "/tariffs", tariff)["id"] for tariff in TARIFFS]

        functions = []
        for name, client, tariff, memory in FUNCTIONS:
            body = {"name": name, "client_id": client_ids[client], "tariff_id": tariff_ids[tariff]}
            functions.append((post(http, "/functions", body)["id"], memory))

        valid_from = (datetime.now(UTC) + timedelta(days=14)).isoformat()
        new_version = {**TARIFFS[0], "price_per_call": "0.00025", "valid_from": valid_from}
        del new_version["name"]
        post(http, f"/tariffs/{tariff_ids[0]}/versions", new_version)

        events = make_events(functions, args.days, args.events)
        accepted = 0
        for start in range(0, len(events), 500):
            accepted += post(http, "/metrics/batch", {"events": events[start:start + 500]})["accepted"]

        duplicate = http.post("/metrics", json=events[0])
        conflict = http.post("/metrics", json={**events[1], "duration_ms": events[1]["duration_ms"] + 1})

    print(f"Клиентов: {len(client_ids)}, тарифов: {len(tariff_ids)}, функций: {len(functions)}")
    print(f"Событий принято: {accepted}")
    print(f"Повтор события: {duplicate.status_code}, конфликт: {conflict.status_code}")


if __name__ == "__main__":
    main()
 