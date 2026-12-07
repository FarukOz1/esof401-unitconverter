import json
import logging
import math
import os
from datetime import datetime, timezone
from time import perf_counter

from flask import Flask, Response, g, request
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    Info,
    generate_latest,
)
from waitress import serve
from werkzeug.exceptions import HTTPException


# Each factor converts one unit to the base unit for its group.
UNITS = {
    "length": {"mm": 0.001, "cm": 0.01, "m": 1, "km": 1000, "mi": 1609.344},
    "mass": {"g": 0.001, "kg": 1, "lb": 0.45359237},
    "time": {"s": 1, "min": 60, "h": 3600},
}


class JsonLogFormatter(logging.Formatter):
    def format(self, record):
        entry = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        for field in ("method", "endpoint", "status", "duration_ms"):
            if hasattr(record, field):
                entry[field] = getattr(record, field)
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry)


def create_app():
    app = Flask(__name__, static_folder=None)
    student = os.environ.get("DEMO_NAME", "").strip() or "ESOF401"
    registry = CollectorRegistry()
    requests = Counter(
        "converter_http_requests_total",
        "Completed API requests",
        ["endpoint", "status"],
        registry=registry,
    )
    duration = Histogram(
        "converter_http_request_duration_seconds",
        "Time spent handling an API request in seconds",
        ["endpoint"],
        buckets=(0.0001, 0.00025, 0.0005, 0.001, 0.0025, 0.005, 0.01, 0.05, 0.1, 1),
        registry=registry,
    )
    Info("converter_demo", "Name shown during the demo", registry=registry).info(
        {"student": student}
    )

    @app.get("/units")
    def units():
        return {group: list(factors) for group, factors in UNITS.items()}

    @app.get("/convert")
    def convert():
        source = request.args.get("from", "").strip().lower()
        target = request.args.get("to", "").strip().lower()
        try:
            value = float(request.args.get("value", ""))
        except ValueError:
            return {"error": "value must be a number"}, 400

        if not math.isfinite(value):
            return {"error": "value must be a finite number"}, 400

        for factors in UNITS.values():
            if source in factors and target in factors:
                result = value * (factors[source] / factors[target])
                if not math.isfinite(result):
                    return {"error": "result is outside the supported range"}, 400
                return {"value": value, "from": source, "to": target, "result": result}

        return {"error": "choose two units from the same group in /units"}, 400

    @app.get("/health")
    def health():
        return {"status": "ok", "student": student}

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(registry), content_type=CONTENT_TYPE_LATEST)

    @app.errorhandler(HTTPException)
    def http_error(error):
        response = error.get_response()
        response.set_data(app.json.dumps({"error": error.name}))
        response.mimetype = "application/json"
        return response

    @app.before_request
    def start_timer():
        g.started_at = perf_counter()

    @app.after_request
    def record_request(response):
        endpoint = request.endpoint or "unmatched"
        # Keep Prometheus scrapes and Docker health probes out of the demo traffic.
        if endpoint in ("metrics", "health") and response.status_code < 400:
            return response

        status = response.status_code
        elapsed = perf_counter() - g.started_at
        requests.labels(endpoint, str(status)).inc()
        duration.labels(endpoint).observe(elapsed)

        level = logging.INFO
        if status >= 500:
            level = logging.ERROR
        elif status >= 400:
            level = logging.WARNING
        app.logger.log(
            level,
            "request completed",
            extra={
                "method": request.method,
                "endpoint": endpoint,
                "status": status,
                "duration_ms": round(elapsed * 1000, 3),
            },
        )
        return response

    return app


if __name__ == "__main__":
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler])

    app = create_app()
    host = os.environ.get("APP_HOST", "127.0.0.1")
    port = int(os.environ.get("APP_PORT", "8000"))
    serve(app, host=host, port=port)
