import json
import logging
import sys
from datetime import datetime, timezone
from time import perf_counter

from fastapi import Response
from prometheus_client import Counter, Gauge, Histogram
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST


class JsonLog(logging.Formatter):
    def format(self, record):
        return json.dumps({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "event": record.getMessage(),
            "order_id": record.order_id
        })


log = logging.getLogger("coffee")
log.setLevel(logging.INFO)
log.propagate = False
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(JsonLog())
log.addHandler(handler)

created = Counter("orders_created_total", "Paid orders", ["drink"])
active = Gauge("orders_in_progress", "Unfinished orders")
requests = Counter("http_requests_total", "Requests",
                   ["method", "path", "status"])
duration = Histogram("http_request_duration_seconds", "Latency",
                     ["method", "path"],
                     buckets=(.005, .01, .1, .2, .21, .25, .5, 1, 5))


async def monitor(request, call_next):
    if request.url.path in ("/metrics", "/health"):
        return await call_next(request)
    start = perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        path = getattr(route, "path", "unmatched")
        requests.labels(request.method, path, status).inc()
        duration.labels(request.method, path).observe(
            perf_counter() - start
        )


async def metrics():
    return Response(generate_latest(),
                    headers={"Content-Type": CONTENT_TYPE_LATEST})
