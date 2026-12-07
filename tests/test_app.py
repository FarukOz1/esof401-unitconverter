import unittest
from unittest.mock import patch

from app import create_app


class ConverterTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.client = self.app.test_client()

    def test_health(self):
        with patch.dict("os.environ", {"DEMO_NAME": "Course Demo"}):
            response = create_app().test_client().get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"status": "ok", "student": "Course Demo"})

    def test_units(self):
        response = self.client.get("/units")
        self.assertEqual(response.status_code, 200)
        self.assertIn("km", response.json["length"])
        self.assertIn("kg", response.json["mass"])
        self.assertIn("h", response.json["time"])

    def test_converter_page(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Unit Converter", response.data)
        self.assertIn(b'action="/convert"', response.data)
        self.assertIn(b'value="km" selected', response.data)

    def test_conversions(self):
        cases = [
            ("2.5", "km", "m", 2500),
            ("2.5", "lb", "kg", 1.133980925),
            ("1.5", "h", "min", 90),
            ("-2", "CM", "mm", -20),
            ("1e308", "km", "km", 1e308),
        ]
        for value, source, target, result in cases:
            with self.subTest(value=value, source=source, target=target):
                response = self.client.get(
                    "/convert", query_string={"value": value, "from": source, "to": target}
                )
                self.assertEqual(response.status_code, 200)
                self.assertAlmostEqual(response.json["result"], result)

    def test_invalid_inputs(self):
        queries = [
            "",
            "?value=abc&from=km&to=m",
            "?value=NaN&from=km&to=m",
            "?value=inf&from=km&to=m",
            "?value=1e308&from=km&to=mm",
            "?value=2&from=km&to=kg",
            "?value=2&from=bad&to=m",
        ]
        with self.assertLogs(self.app.logger, level="WARNING") as logs:
            for query in queries:
                with self.subTest(query=query):
                    response = self.client.get("/convert" + query)
                    self.assertEqual(response.status_code, 400)
                    self.assertIn("error", response.json)
        self.assertEqual(len(logs.records), len(queries))

    def test_metrics_count_requests_by_status(self):
        with self.assertLogs(self.app.logger, level="INFO") as logs:
            self.client.get("/convert?value=2&from=km&to=m")
            self.client.get("/convert?value=2&from=km&to=kg")
            self.client.get("/health")
            self.client.get("/metrics")
        metrics = self.client.get("/metrics").get_data(as_text=True)
        self.assertIn('converter_http_requests_total{endpoint="convert",status="200"} 1.0', metrics)
        self.assertIn('converter_http_requests_total{endpoint="convert",status="400"} 1.0', metrics)
        self.assertIn('converter_http_request_duration_seconds_count{endpoint="convert"} 2.0', metrics)
        self.assertNotIn('endpoint="health"', metrics)
        self.assertNotIn('endpoint="metrics"', metrics)
        self.assertEqual([record.levelname for record in logs.records], ["INFO", "WARNING"])

    def test_internal_error_is_logged_and_counted(self):
        with patch.dict(self.app.view_functions, {"convert": self.fail_request}):
            with self.assertLogs(self.app.logger, level="ERROR") as logs:
                response = self.client.get("/convert")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json, {"error": "Internal Server Error"})
        self.assertEqual(logs.records[-1].status, 500)
        metrics = self.client.get("/metrics").get_data(as_text=True)
        self.assertIn('converter_http_requests_total{endpoint="convert",status="500"} 1.0', metrics)

    @staticmethod
    def fail_request():
        raise RuntimeError("deliberate test failure")
