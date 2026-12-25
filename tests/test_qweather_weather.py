import contextlib
import gzip
import importlib.util
import io
import json
import os
import re
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

MODULE_PATH = Path(__file__).resolve().parents[1] / "qweather" / "qweather-weather.py"
ROOT = Path(__file__).resolve().parents[1]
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
SAMPLE_GEO = {
    "code": "200",
    "location": [{"tz": "Asia/Shanghai", "utcOffset": "+08:00"}],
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
        barrier = threading.Barrier(4, timeout=5)
        seen = {}

        def fake_get(base, headers, path, params, *, required=True):
            barrier.wait()
            seen[path] = required
            return path

        with mock.patch.object(qweather_weather, "get", fake_get):
            result = qweather_weather.fetch_all("https://api.example", {}, 1.0, 2.0, 7)

        self.assertEqual(set(result), {"current", "hourly", "daily", "geo"})
        self.assertEqual(result["current"], "/weather/v1/current/1.00/2.00")
        self.assertEqual(result["hourly"], "/weather/v1/hourly/1.00/2.00")
        self.assertEqual(result["daily"], "/weather/v1/daily/1.00/2.00")
        self.assertEqual(result["geo"], "/geo/v2/city/lookup")
        self.assertIs(seen["/geo/v2/city/lookup"], False)

    def test_main_returns_forecast_and_float_coordinates(self):
        def fake_get(base, headers, path, params, *, required=True):
            if "/current/" in path:
                return SAMPLE_CURRENT
            if "/hourly/" in path:
                return SAMPLE_HOURLY
            if "/daily/" in path:
                return SAMPLE_DAILY
            if path == "/geo/v2/city/lookup":
                return SAMPLE_GEO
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
        self.assertEqual(forecast["timezone"], "Asia/Shanghai")

    def test_main_omits_timezone_when_geo_lookup_is_unavailable(self):
        def fake_get(base, headers, path, params, *, required=True):
            if "/current/" in path:
                return SAMPLE_CURRENT
            if "/hourly/" in path:
                return SAMPLE_HOURLY
            if "/daily/" in path:
                return SAMPLE_DAILY
            if path == "/geo/v2/city/lookup":
                return None
            raise AssertionError(path)

        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.object(
            qweather_weather,
            "credentials",
            return_value=("abc.qweatherapi.com", {"method": "apikey", "key": "k"}, 7),
        ), mock.patch.object(qweather_weather, "get", fake_get), mock.patch.object(
            qweather_weather.sys,
            "stdin",
            io.StringIO('{"latitude":"22.55","longitude":"114.07"}'),
        ), mock.patch.object(qweather_weather.sys, "stdout", stdout), contextlib.redirect_stderr(stderr):
            qweather_weather.main()

        forecast = json.loads(stdout.getvalue())
        self.assertNotIn("timezone", forecast)
        self.assertIn("current", forecast)
        self.assertEqual(forecast["utc_offset_seconds"], 28800)
        self.assertEqual(stderr.getvalue(), "")

    def test_build_uses_geo_offset_when_timestamps_have_no_offset(self):
        current = dict(SAMPLE_CURRENT, validTime="2024-05-31T11:15")
        hourly = dict(
            SAMPLE_HOURLY,
            hours=[dict(SAMPLE_HOURLY["hours"][0], forecastTime="2024-05-31T11:00")],
        )
        forecast = qweather_weather.build(
            {"latitude": 22.55, "longitude": 114.07},
            current,
            hourly,
            SAMPLE_DAILY,
            timezone="Asia/Shanghai",
            fallback_offset=28800,
        )
        self.assertEqual(forecast["timezone"], "Asia/Shanghai")
        self.assertEqual(forecast["utc_offset_seconds"], 28800)

    def test_current_readings_stay_observed_when_hourly_starts_next_hour(self):
        hourly = {
            "hours": [
                dict(
                    SAMPLE_HOURLY["hours"][0],
                    forecastTime="2024-05-31T12:00+08:00",
                )
            ]
        }
        forecast = qweather_weather.build(
            {"latitude": 22.55, "longitude": 114.07},
            SAMPLE_CURRENT,
            hourly,
            SAMPLE_DAILY,
        )
        current = forecast["current"]
        self.assertEqual(current["time"], "2024-05-31T12:00")
        self.assertEqual(current["temperature_2m"], 31.71)
        self.assertEqual(current["apparent_temperature"], 33.64)
        self.assertEqual(current["relative_humidity_2m"], 69.0)
        self.assertEqual(current["weather_code"], 2)
        self.assertEqual(current["surface_pressure"], 1001.5)
        self.assertEqual(current["wind_speed_10m"], 17.1)
        self.assertEqual(current["wind_direction_10m"], 226)
        self.assertEqual(forecast["hourly"]["time"], ["2024-05-31T12:00"])
        self.assertEqual(forecast["hourly"]["weather_code"], [3])
        self.assertEqual(forecast["hourly"]["wind_speed_10m"], [12.3])
        self.assertEqual(forecast["hourly"]["relative_humidity_2m"], [76.0])

    def test_geo_timezone_and_offset_parsing(self):
        self.assertEqual(qweather_weather.geo_timezone(SAMPLE_GEO), ("Asia/Shanghai", 28800))
        self.assertEqual(
            qweather_weather.geo_timezone({"code": "400", "location": SAMPLE_GEO["location"]}),
            (None, None),
        )
        self.assertEqual(qweather_weather.geo_timezone({"code": "200", "location": []}), (None, None))
        self.assertEqual(qweather_weather.geo_timezone(None), (None, None))
        self.assertEqual(qweather_weather.parse_utc_offset("-0500"), -18000)
        self.assertIsNone(qweather_weather.parse_utc_offset("bad"))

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

        self.assertIsNone(
            qweather_weather.decode_body(
                FakeResponse(
                    gzip.compress(b"x" * 5000)[:-4],
                    {"Content-Encoding": "gzip"},
                ),
                required=False,
            )
        )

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

    def test_get_optional_returns_none_on_transport_error(self):
        class FakeOpener:
            def open(self, request, timeout=None):
                raise urllib.error.URLError("boom")

        stderr = io.StringIO()
        with mock.patch.object(qweather_weather, "OPENER", FakeOpener()):
            with contextlib.redirect_stderr(stderr):
                self.assertIsNone(
                    qweather_weather.get("https://api.example", {}, "/x", {}, required=False)
                )
        self.assertEqual(stderr.getvalue(), "")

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


    def test_manifest_and_registry_metadata_match_store_contract(self):
        plugin = json.loads((ROOT / "qweather" / "plugin.json").read_text(encoding="utf-8"))
        registry = json.loads(
            (ROOT / "plugins" / "lingdiansr-qweather.json").read_text(encoding="utf-8")
        )

        self.assertEqual(plugin["id"], "qweather")
        self.assertEqual(plugin["name"], "QWeather")
        self.assertEqual(plugin["type"], "weather")
        self.assertEqual(plugin["capabilities"], ["weather-provider"])
        self.assertEqual(plugin["requires_dms"], ">=2.1.2")
        self.assertEqual(plugin["permissions"], ["settings_read", "settings_write", "network"])
        self.assertEqual(plugin["settings"], "./QWeatherSettings.qml")
        self.assertEqual(plugin["weather"]["command"], "./qweather-weather.py")
        self.assertEqual(plugin["weather"]["name"], "和风天气")

        self.assertEqual(registry["id"], plugin["id"])
        self.assertEqual(registry["name"], plugin["name"])
        self.assertEqual(registry["capabilities"], ["weather-provider"])
        self.assertEqual(registry["category"], "weather")
        self.assertEqual(registry["repo"], "https://github.com/lingdiansr/dms-qweather")
        self.assertEqual(registry["path"], "qweather")
        self.assertEqual(registry["requires_dms"], ">=2.1.2")
        self.assertEqual(registry["license"], "MIT")
        self.assertEqual(
            registry["description"],
            "QWeather (和风天气) v1 provider for the DMS weather service. "
            "Requires the account API Host and an API Key or JWT credentials.",
        )
        self.assertEqual(
            registry["dependencies"],
            ["python3", "python-cryptography (optional, JWT authentication)"],
        )
        self.assertEqual(
            registry["screenshot"],
            "https://raw.githubusercontent.com/lingdiansr/dms-qweather/main/screenshot.png",
        )

        self.assertFalse((ROOT / "plugins" / "ldsr-qweather.json").exists())
        self.assertTrue(os.access(ROOT / "qweather" / "qweather-weather.py", os.X_OK))

    def test_settings_translations_cover_all_trfor_terms(self):
        qml = (ROOT / "qweather" / "QWeatherSettings.qml").read_text(encoding="utf-8")
        terms = re.findall(r'I18n\.trFor\("qweather",\s*"([^"]+)"\)', qml)
        self.assertGreater(len(terms), 0)
        self.assertIsNone(re.search(r"[\u4e00-\u9fff]", qml))

        translations = json.loads(
            (ROOT / "qweather" / "translations" / "zh_CN.json").read_text(encoding="utf-8")
        )
        for term in terms:
            self.assertIn(term, translations)
            self.assertEqual(set(translations[term]), {term})
            self.assertTrue(translations[term][term])
        for key, bucket in translations.items():
            self.assertEqual(set(bucket), {key})
            self.assertTrue(bucket[key])


if __name__ == "__main__":
    unittest.main()
