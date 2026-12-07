import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen


APP = "http://127.0.0.1:8000"
GRAFANA = "http://127.0.0.1:3000"
JAEGER = "http://127.0.0.1:16686"
PROMETHEUS = GRAFANA + "/api/datasources/proxy/uid/prometheus"
REQUESTS = 'converter_http_requests_total{job="unit-converter",endpoint="convert"}'


def get_json(url):
    with urlopen(url, timeout=3) as response:
        return json.load(response)


def wait_for(label, check):
    deadline = time.monotonic() + 45
    result = None
    while time.monotonic() < deadline:
        try:
            result = check()
            if result:
                return result
        except (URLError, ConnectionError, TimeoutError) as error:
            result = error
        time.sleep(1)
    raise RuntimeError(f"Timed out waiting for {label}. Last result: {result}")


def query(expression):
    url = PROMETHEUS + "/api/v1/query?" + urlencode({"query": expression})
    return get_json(url)["data"]["result"]


def counts():
    return {item["metric"]["status"]: float(item["value"][1]) for item in query(REQUESTS)}


def latest_scrape():
    samples = query('timestamp(up{job="unit-converter"} == 1)')
    return float(samples[0]["value"][1]) if samples else 0


def request_pair():
    with urlopen(APP + "/convert?value=2.5&from=km&to=m", timeout=3) as response:
        good = json.load(response)
        trace_id = response.headers.get("X-Trace-Id")
    if good.get("result") != 2500:
        raise RuntimeError(f"Unexpected conversion: {good}")
    if not trace_id:
        raise RuntimeError("The conversion response did not include a trace ID.")
    try:
        get_json(APP + "/convert?value=2.5&from=km&to=kg")
    except HTTPError as error:
        if error.code == 400:
            return trace_id
        raise
    raise RuntimeError("Expected HTTP 400 for a conversion between different groups.")


def conversion_trace(trace_id):
    data = get_json(JAEGER + "/api/v3/traces/" + trace_id)["result"]
    spans = [
        span
        for resource in data["resourceSpans"]
        for scope in resource["scopeSpans"]
        for span in scope["spans"]
    ]
    root_ids = {span["spanId"] for span in spans if span["name"] == "GET /convert"}
    return any(
        span["name"] == "convert units" and span.get("parentSpanId") in root_ids
        for span in spans
    )


def check_stack():
    wait_for("the API", lambda: get_json(APP + "/health").get("status") == "ok")
    dashboard = wait_for(
        "the Grafana dashboard", lambda: get_json(GRAFANA + "/api/dashboards/uid/unit-converter")
    )
    if not dashboard["meta"]["provisioned"] or len(dashboard["dashboard"]["panels"]) < 2:
        raise RuntimeError("Expected the provisioned dashboard with at least two panels.")

    last_scrape = wait_for("Prometheus to scrape the API", latest_scrape)
    wait_for("a fresh scrape before measuring the counters", lambda: latest_scrape() > last_scrape)
    wait_for("Jaeger to start", lambda: get_json(JAEGER + "/api/v3/services").get("services") is not None)
    before = counts()
    trace_id = request_pair()

    def new_counts():
        current = counts()
        if all(current.get(status, 0) > before.get(status, 0) for status in ("200", "400")):
            return current
        return None

    after = wait_for("both HTTP statuses to appear in Grafana's data source", new_counts)
    print(f"Grafana can read the API counters: HTTP 200 = {after['200']:.0f}, HTTP 400 = {after['400']:.0f}")
    wait_for("a conversion trace with both spans", lambda: conversion_trace(trace_id))
    print(f"Jaeger received GET /convert and its child span: {trace_id}")


if __name__ == "__main__":
    check_stack()
