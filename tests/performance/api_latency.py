"""N8: p95 under 200 ms for reads with 20 concurrent clients.

    docker compose exec -T -e TOKEN=... api python - < tests/performance/api_latency.py

It runs next to the server, because the port forwarding of Docker Desktop can be slower than the API itself.
Set ENVPROOF_REQUESTS_PER_MINUTE high on the server first, or the rate limit answers instead.
"""

from __future__ import annotations

import http.client
import json
import os
import statistics
import threading
import time

CLIENTS, SECONDS, LIMIT_MS = 20, 8, 200
HEADERS = {"Authorization": f"Bearer {os.environ['TOKEN']}"}


def get(connection: http.client.HTTPConnection, path: str) -> tuple[int, bytes]:
    connection.request("GET", path, headers=HEADERS)
    response = connection.getresponse()
    return response.status, response.read()


def measure(path: str) -> tuple[list[float], int]:
    times: list[float] = []
    bad: list[int] = []
    end = time.perf_counter() + SECONDS

    def client() -> None:
        connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=10)
        while time.perf_counter() < end:
            started = time.perf_counter()
            status, _ = get(connection, path)
            times.append((time.perf_counter() - started) * 1000)
            if status != 200:
                bad.append(status)

    threads = [threading.Thread(target=client) for _ in range(CLIENTS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return times, len(bad)


def main() -> None:
    _, body = get(http.client.HTTPConnection("127.0.0.1", 8000, timeout=10), "/api/v1/runs?verdict=failed&limit=1")
    newest = json.loads(body)["items"][0]["id"]
    failed = False
    for path in ("/api/v1/runs", f"/api/v1/runs/{newest}", "/api/v1/repositories"):
        times, bad = measure(path)
        p95 = statistics.quantiles(times, n=20)[18]
        failed |= p95 > LIMIT_MS or bad > 0
        rate = len(times) / SECONDS
        name = path.replace(newest, "{id}")
        print(f"{name}: p50 {statistics.median(times):.0f} ms, p95 {p95:.0f} ms, {rate:.0f}/s, {bad} errors")
    raise SystemExit(failed)


if __name__ == "__main__":
    main()
