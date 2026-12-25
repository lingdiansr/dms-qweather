import contextlib
import gzip
import importlib.util
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

MODULE_PATH = Path(__file__).resolve().parents[1] / "qweather" / "qweather-weather.py"
spec = importlib.util.spec_from_file_location("qweather_weather", MODULE_PATH)
qweather_weather = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qweather_weather)

SAMPLE_CURRENT = {
    "validTime": "2024-05-31T11:15+08:00",
    "condition": {"code": "102"},
    "temperature": {"value": 31.71},
    "feelsLike": {"value": 33.64},
    "humidity": 0.69,
    "wind": {"direction": {"degree": 226}, "speed": {"value": 4.74}},
    "pressure": {"value": 1001.5},
}
SAMPLE_HOURLY = {
    "hours": [{
        "forecastTime": "2024-05-31T11:00+08:00",
        "condition": {"code": "104"},
        "temperature": {"value": 31.12},
        "feelsLike": {"value": 34.31},
        "humidity": 0.76,
        "wind": {"speed": {"value": 3.42}},
        "precipitation": {"probability": 0.31},
        "pressure": {"value": 1001.5},
        "visibility": {"value": 14780},
        "dewPoint": {"value": 26.44},
        "uvIndex": 6,
    }]
}
SAMPLE_DAILY = {
    "days": [{
        "forecastStartTime": "2024-05-31T00:00+08:00",
        "astro": {
            "sunrise": "2024-05-31T04:52+08:00",
            "sunset": "2024-05-31T19:37+08:00",
            "moonrise": "2024-05-31T02:00+08:00",
            "moonset": "2024-05-31T15:00+08:00",
        },
        "temperatureMax": {"value": 32.0},
        "temperatureMin": {"value": 21.0},
        "daytime": {"condition": {"code": "102"}, "precipitation": {"probability": 0.2}},
        "nighttime": {"condition": {"code": "305"}, "precipitation": {"probability": 0.5}},
    }]
}


class FakeResponse:
    def __init__(self, body, headers):
        self.body = body
        self.headers = headers

    def read(self, size=-1):
        if size is None or size < 0:
            return self.body
        return self.body[:size]


class QWeatherWeatherTests(unittest.TestCase):
    def test_parse_time_supports_z_and_compact_offset(self):
        self.assertEqual(
            qweather_weather.parse_time("2024-05-31T03:00Z").utcoffset().total_seconds(), 0
        )
        self.assertEqual(
            qweather_weather.parse_time("2024-05-31T11:00+0800").utcoffset().total_seconds(),
            28800,
        )
        self.assertIsNone(qweather_weather.parse_time("bad"))

    def test_normalize_base_requires_https_and_netloc(self):
        self.assertEqual(
            qweather_weather.normalize_base("abc.qweatherapi.com"),
            "https://abc.qweatherapi.com",
        )
        self.assertEqual(
            qweather_weather.normalize_base("https://abc.qweatherapi.com/"),
            "https://abc.qweatherapi.com",
        )
        for host in ("", "   ", "http://abc.qweatherapi.com", "https://"):
            self.assertIsNone(qweather_weather.normalize_base(host), host)

    def test_parse_request_normalizes_coordinates(self):
        request = qweather_weather.parse_request({"latitude": "22.55", "longitude": "114.07"})
        self.assertEqual(request, {"latitude": 22.55, "longitude": 114.07})
        self.assertIsInstance(request["latitude"], float)
        self.assertIsInstance(request["longitude"], float)

        bad_requests = [
            {"latitude": 91, "longitude": 0},
            {"latitude": 0, "longitude": -181},
            {"latitude": True, "longitude": 0},
            {"latitude": None, "longitude": 0},
            {"latitude": "not-a-number", "longitude": 0},
            {"longitude": 0},
            ["not", "a", "dict"],
        ]
        for bad in bad_requests:
            with self.subTest(bad=bad):
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as ctx:
                        qweather_weather.parse_request(bad)
                self.assertEqual(ctx.exception.code, 1)

    def test_fetch_all_issues_requests_concurrently(self):
        barrier = threading.Barrier(3, timeout=2)

        def fake_get(base, headers, path, params):
            barrier.wait()
            return path

        with mock.patch.object(qweather_weather, "get", fake_get):
            result = qweather_weather.fetch_all("https://api.example", {}, 1.0, 2.0, 7)

        self.assertEqual(set(result), {"current", "hourly", "daily"})
        self.assertEqual(result["current"], "/weather/v1/current/1.00/2.00")
        self.assertEqual(result["hourly"], "/weather/v1/hourly/1.00/2.00")
        self.assertEqual(result["daily"], "/weather/v1/daily/1.00/2.00")

    def test_main_returns_forecast_and_float_coordinates(self):
        def fake_get(base, headers, path, params):
            if "/current/" in path:
                return SAMPLE_CURRENT
            if "/hourly/" in path:
                return SAMPLE_HOURLY
            if "/daily/" in path:
                return SAMPLE_DAILY
            raise AssertionError(path)

        stdout = io.StringIO()
        with mock.patch.object(
            qweather_weather,
            "credentials",
            return_value=("abc.qweatherapi.com", {"method": "apikey", "key": "k"}, 7),
        ), mock.patch.object(qweather_weather, "get", fake_get), mock.patch.object(
            qweather_weather.sys,
            "stdin",
            io.StringIO('{"latitude":"22.55","longitude":"114.07"}'),
        ), mock.patch.object(qweather_weather.sys, "stdout", stdout):
            qweather_weather.main()

        forecast = json.loads(stdout.getvalue())
        self.assertEqual(forecast["latitude"], 22.55)
        self.assertEqual(forecast["longitude"], 114.07)
        self.assertEqual(forecast["current"]["time"], "2024-05-31T11:15")
        self.assertEqual(forecast["current"]["weather_code"], 2)
        self.assertEqual(forecast["current"]["wind_speed_10m"], 17.1)
        self.assertEqual(forecast["hourly"]["precipitation_probability"], [31])
        self.assertEqual(forecast["daily"]["precipitation_probability_max"], [50])
        self.assertEqual(forecast["utc_offset_seconds"], 28800)

    def test_decode_body_handles_gzip_and_rejects_truncated(self):
        response = FakeResponse(
            gzip.compress(b'{"ok":1}'),
            {"Content-Encoding": "gzip"},
        )
        self.assertEqual(qweather_weather.decode_body(response), '{"ok":1}')

        truncated = FakeResponse(
            gzip.compress(b"x" * 5000)[:-4],
            {"Content-Encoding": "gzip"},
        )
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as ctx:
                qweather_weather.decode_body(truncated)
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("invalid gzip data", stderr.getvalue())

    def test_read_error_body_bounds_and_decodes(self):
        error = urllib.error.HTTPError(
            "https://api.example/x",
            500,
            "Server Error",
            {"Content-Encoding": "gzip"},
            io.BytesIO(gzip.compress(b'{"error":"bad"}')),
        )
        self.assertEqual(qweather_weather.read_error_body(error), '{"error":"bad"}')
        error.close()

        truncated = urllib.error.HTTPError(
            "https://api.example/x",
            500,
            "Server Error",
            {"Content-Encoding": "gzip"},
            io.BytesIO(gzip.compress(b"x" * 5000)[:-4]),
        )
        self.assertEqual(qweather_weather.read_error_body(truncated), "")
        truncated.close()

    def test_redirect_handler_rejects_cross_origin(self):
        handler = qweather_weather.SameOriginRedirectHandler()
        request = urllib.request.Request("https://api.qweatherapi.com/x")

        with self.assertRaises(urllib.error.URLError):
            handler.redirect_request(
                request, None, 302, "Found", {}, "https://evil.example/x"
            )

        redirected = handler.redirect_request(
            request, None, 302, "Found", {}, "https://api.qweatherapi.com/y"
        )
        self.assertIsInstance(redirected, urllib.request.Request)

    def test_get_uses_timeout_and_reports_transport_error(self):
        timeouts = []

        class FakeOpener:
            def open(self, request, timeout=None):
                timeouts.append(timeout)
                raise urllib.error.URLError("boom")

        stderr = io.StringIO()
        with mock.patch.object(qweather_weather, "OPENER", FakeOpener()):
            with contextlib.redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as ctx:
                    qweather_weather.get("https://api.example", {}, "/x", {})
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("QWeather request failed: boom", stderr.getvalue())
        self.assertEqual(timeouts, [5])

    def test_credentials_clamps_days_to_three(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = os.path.join(tmp, "plugin_settings.json")
            with open(settings_path, "w", encoding="utf-8") as handle:
                json.dump({"qweather": {"forecastDays": 1}}, handle)

            with mock.patch.object(
                qweather_weather, "plugin_settings_path", lambda: settings_path
            ), mock.patch.object(
                qweather_weather, "CONFIG_PATH", os.path.join(tmp, "missing.json")
            ), mock.patch.dict(
                os.environ,
                {
                    "QWEATHER_API_HOST": "abc.qweatherapi.com",
                    "QWEATHER_API_KEY": "key",
                },
                clear=True,
            ):
                host, auth, days = qweather_weather.credentials()

        self.assertEqual(host, "abc.qweatherapi.com")
        self.assertEqual(auth, {"method": "apikey", "key": "key"})
        self.assertEqual(days, 3)

    def test_wmo_code_unknown_is_overcast(self):
        self.assertEqual(qweather_weather.wmo_code({"code": "777"}), 3)
        self.assertEqual(qweather_weather.wmo_code(None), 3)
        self.assertEqual(qweather_weather.wmo_code({"code": "100"}), 0)


if __name__ == "__main__":
    unittest.main()
