#!/usr/bin/env python3
"""DMS weather provider: QWeather (和风天气) v1 -> Open-Meteo forecast JSON.

Reads {"latitude": .., "longitude": ..} on stdin and writes one forecast on
stdout in the shape the DMS weather service reads.

Credentials, in order: environment variables, the plugin settings (API Host and
either an API Key or JWT fields in the DMS GUI), then
~/.config/dms/qweather.json:

    {"api_host": "...", "api_key": "..."}

API Host is the per-account host from the QWeather console, for example
h2a9cf3mhs.xy.qweatherapi.com. Authentication is either an API KEY credential
(X-QW-Api-Key) or a JSON Web Token signed with an Ed25519 private key
(Authorization: Bearer). JWT requires python-cryptography.
"""

import base64
import gzip
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

CONFIG_PATH = os.environ.get("QWEATHER_CONFIG", os.path.expanduser("~/.config/dms/qweather.json"))
TIMEOUT = 5
DEFAULT_DAYS = 7
ERROR_BODY_LIMIT = 64 * 1024

# QWeather condition.code -> WMO weather code, the codes DMS uses for its icons.
WMO = {
    "100": 0,    # 晴
    "101": 2,    # 多云
    "102": 2,    # 少云
    "103": 2,    # 晴间多云
    "104": 3,    # 阴
    "300": 80,   # 阵雨
    "301": 82,   # 强阵雨
    "302": 95,   # 雷阵雨
    "303": 95,   # 强雷阵雨
    "304": 96,   # 雷阵雨伴有冰雹
    "305": 61,   # 小雨
    "306": 63,   # 中雨
    "307": 65,   # 大雨
    "308": 65,   # 极端降雨
    "309": 51,   # 毛毛雨/细雨
    "310": 65,   # 暴雨
    "311": 65,   # 大暴雨
    "312": 65,   # 特大暴雨
    "313": 66,   # 冻雨
    "314": 61,   # 小到中雨
    "315": 63,   # 中到大雨
    "316": 65,   # 大到暴雨
    "317": 65,   # 暴雨到大暴雨
    "318": 65,   # 大暴雨到特大暴雨
    "399": 61,   # 雨
    "400": 71,   # 小雪
    "401": 73,   # 中雪
    "402": 75,   # 大雪
    "403": 75,   # 暴雪
    "404": 66,   # 雨夹雪
    "405": 66,   # 雨雪天气
    "406": 85,   # 阵雨夹雪
    "407": 85,   # 阵雪
    "408": 71,   # 小到中雪
    "409": 73,   # 中到大雪
    "410": 75,   # 大到暴雪
    "499": 71,   # 雪
    "500": 45,   # 薄雾
    "501": 45,   # 雾
    "502": 45,   # 霾
    "503": 45,   # 扬沙
    "504": 45,   # 浮尘
    "507": 45,   # 沙尘暴
    "508": 45,   # 强沙尘暴
    "509": 45,   # 浓雾
    "510": 45,   # 强浓雾
    "511": 45,   # 中度霾
    "512": 45,   # 重度霾
    "513": 45,   # 严重霾
    "514": 45,   # 大雾
    "515": 45,   # 特强浓雾
    "900": 0,    # 热
    "901": 0,    # 冷
    "999": 3,    # 未知
}


def fail(message):
    print(message, file=sys.stderr)
    raise SystemExit(1)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (FileNotFoundError, OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def parse_request(data):
    if not isinstance(data, dict):
        fail("invalid request: expected JSON with latitude and longitude")

    def coordinate(key, limit):
        value = data.get(key)
        if isinstance(value, bool) or value is None:
            fail("invalid request: expected JSON with latitude and longitude")
        try:
            number = float(value)
        except (TypeError, ValueError):
            fail("invalid request: expected JSON with latitude and longitude")
        if not -limit <= number <= limit:
            fail("invalid request: latitude or longitude out of range")
        return number

    return {
        "latitude": coordinate("latitude", 90),
        "longitude": coordinate("longitude", 180),
    }


def plugin_settings_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "dms", "plugin_settings.json")


def credentials():
    settings = read_json(plugin_settings_path()) or {}
    gui = settings.get("qweather") or {}
    legacy = read_json(CONFIG_PATH) or {}

    def pick(*values):
        for value in values:
            if value:
                return value
        return None

    host = pick(
        os.environ.get("QWEATHER_API_HOST"),
        gui.get("apiHost"),
        gui.get("api_host"),
        legacy.get("api_host"),
        legacy.get("apiHost"),
    )
    auth_method = (
        pick(os.environ.get("QWEATHER_AUTH"), gui.get("authMethod"), "apikey") or "apikey"
    ).lower()
    try:
        days = int(pick(gui.get("forecastDays"), legacy.get("forecastDays"), DEFAULT_DAYS))
    except (TypeError, ValueError):
        days = DEFAULT_DAYS
    days = max(3, min(10, days))

    if not host:
        fail("missing QWeather API Host: fill it in the plugin settings")

    if auth_method == "jwt":
        auth = {
            "method": "jwt",
            "developer_id": pick(
                os.environ.get("QWEATHER_JWT_DEVELOPER_ID"),
                gui.get("jwtDeveloperId"),
                legacy.get("jwt_developer_id"),
            ),
            "project_id": pick(
                os.environ.get("QWEATHER_JWT_PROJECT_ID"),
                gui.get("jwtProjectId"),
                legacy.get("jwt_project_id"),
            ),
            "key_id": pick(
                os.environ.get("QWEATHER_JWT_KEY_ID"),
                gui.get("jwtKeyId"),
                legacy.get("jwt_key_id"),
            ),
            "private_key": pick(
                os.environ.get("QWEATHER_JWT_PRIVATE_KEY"),
                gui.get("jwtPrivateKey"),
                legacy.get("jwt_private_key"),
            ),
        }
        missing = [
            label
            for label, key in (
                ("Developer ID", "developer_id"),
                ("Project ID", "project_id"),
                ("Key ID", "key_id"),
                ("private key path", "private_key"),
            )
            if not auth[key]
        ]
        if missing:
            fail("missing JWT credentials: " + ", ".join(missing))
        return host, auth, days

    key = pick(
        os.environ.get("QWEATHER_API_KEY"),
        gui.get("apiKey"),
        gui.get("api_key"),
        legacy.get("api_key"),
        legacy.get("apiKey"),
    )
    if not key:
        fail("missing QWeather API Key: fill it in the plugin settings, or switch authMethod to jwt")
    return host, {"method": "apikey", "key": key}, days


def make_jwt(auth):
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    except ImportError:
        fail("JWT authentication requires python-cryptography: install python-cryptography")

    path = os.path.expanduser(auth["private_key"])
    try:
        with open(path, "rb") as handle:
            private_key = serialization.load_pem_private_key(handle.read(), password=None)
    except (OSError, ValueError, TypeError) as error:
        fail(f"cannot load JWT private key {path}: {error}")
    if not isinstance(private_key, Ed25519PrivateKey):
        fail("JWT private key is not an Ed25519 key")

    now = int(time.time())
    header = {"alg": "EdDSA", "kid": auth["key_id"]}
    payload = {
        "iss": auth["developer_id"],
        "sub": auth["project_id"],
        "iat": now - 30,
        "exp": now + 900,
    }

    def encode(value):
        data = json.dumps(value, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

    signing_input = f"{encode(header)}.{encode(payload)}"
    signature = base64.urlsafe_b64encode(private_key.sign(signing_input.encode("ascii")))
    return f"{signing_input}.{signature.rstrip(b'=').decode('ascii')}"


def auth_headers(auth):
    if auth["method"] == "jwt":
        return {"Authorization": f"Bearer {make_jwt(auth)}"}
    return {"X-QW-Api-Key": auth["key"]}


def normalize_base(host):
    host = (host or "").strip()
    if not host:
        return None
    if "://" not in host:
        host = "https://" + host
    parsed = urllib.parse.urlparse(host)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return None
    return f"https://{parsed.netloc}"


class SameOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old = urllib.parse.urlparse(req.full_url)
        new = urllib.parse.urlparse(newurl)
        if old.scheme != new.scheme or old.netloc != new.netloc:
            raise urllib.error.URLError(f"refusing QWeather redirect to {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(SameOriginRedirectHandler)


def decode_body(response, *, required=True):
    raw = response.read()
    encoding = (response.headers.get("Content-Encoding") or "").lower()
    if encoding == "gzip" or raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except (OSError, EOFError, zlib.error) as error:
            if not required:
                return None
            fail(f"QWeather returned invalid gzip data: {error}")
    return raw.decode("utf-8", "replace")


def read_error_body(error):
    try:
        raw = error.read(ERROR_BODY_LIMIT)
    except (OSError, http.client.HTTPException):
        return ""
    encoding = (error.headers.get("Content-Encoding") or "").lower() if error.headers else ""
    if encoding == "gzip" or raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except (OSError, EOFError, zlib.error):
            return ""
    return raw.decode("utf-8", "replace").strip()


def get(base, headers, path, params, *, required=True):
    query = urllib.parse.urlencode(params)
    url = f"{base}{path}" + (f"?{query}" if query else "")
    request_headers = {
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "User-Agent": "dms-qweather-weather (+https://github.com/duxlabs-dev/dux-shell)",
    }
    request_headers.update(headers)
    request = urllib.request.Request(url, headers=request_headers)
    try:
        with OPENER.open(request, timeout=TIMEOUT) as response:
            body = decode_body(response, required=required)
            if body is None:
                return None
            payload = json.loads(body)
    except urllib.error.HTTPError as error:
        if not required:
            error.close()
            return None
        fail(f"QWeather HTTP {error.code}: {read_error_body(error)}")
    except urllib.error.URLError as error:
        if not required:
            return None
        fail(f"QWeather request failed: {error.reason}")
    except (TimeoutError, OSError, ValueError, http.client.HTTPException) as error:
        if not required:
            return None
        fail(f"QWeather request failed: {error}")
    if not isinstance(payload, dict):
        if not required:
            return None
        fail("QWeather returned an invalid response")
    return payload


def fetch_all(base, headers, latitude, longitude, days):
    params = {"localTime": "true", "lang": "zh"}
    jobs = (
        (
            "current",
            f"/weather/v1/current/{latitude:.2f}/{longitude:.2f}",
            params,
            True,
        ),
        (
            "hourly",
            f"/weather/v1/hourly/{latitude:.2f}/{longitude:.2f}",
            dict(params, hours="24"),
            True,
        ),
        (
            "daily",
            f"/weather/v1/daily/{latitude:.2f}/{longitude:.2f}",
            dict(params, days=str(days)),
            True,
        ),
        (
            "geo",
            "/geo/v2/city/lookup",
            {"location": f"{longitude:.2f},{latitude:.2f}", "number": "1"},
            False,
        ),
    )
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            name: pool.submit(get, base, headers, path, query, required=required)
            for name, path, query, required in jobs
        }
        return {name: futures[name].result() for name in ("current", "hourly", "daily", "geo")}


def parse_time(value):
    if not isinstance(value, str) or not value:
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    if len(text) >= 5 and text[-5] in "+-" and text[-4:].isdigit():
        text = text[:-2] + ":" + text[-2:]
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def parse_utc_offset(value):
    if not isinstance(value, str) or not value.strip():
        return None
    moment = parse_time(f"2000-01-01T00:00{value.strip()}")
    if moment is None:
        return None
    offset = moment.utcoffset()
    return int(offset.total_seconds()) if offset is not None else None


def geo_timezone(payload):
    if not isinstance(payload, dict) or str(payload.get("code")) != "200":
        return None, None
    locations = payload.get("location")
    if not isinstance(locations, list) or not locations or not isinstance(locations[0], dict):
        return None, None
    raw_timezone = locations[0].get("tz")
    timezone = raw_timezone.strip() if isinstance(raw_timezone, str) and raw_timezone.strip() else None
    return timezone, parse_utc_offset(locations[0].get("utcOffset"))


def wall_time(value):
    moment = parse_time(value)
    return moment.strftime("%Y-%m-%dT%H:%M") if moment else None


def offset_seconds(value):
    moment = parse_time(value)
    if moment is None or moment.tzinfo is None:
        return None
    return int(moment.utcoffset().total_seconds())


def number(value):
    if isinstance(value, dict):
        value = value.get("value")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return None


def wmo_code(condition):
    if not isinstance(condition, dict):
        return 3
    return WMO.get(str(condition.get("code")), 3)


def astro_by_date(days):
    result = {}
    for day in days:
        start = wall_time(day.get("forecastStartTime")) or ""
        date = start[:10]
        if not date:
            continue
        astro = day.get("astro") or {}
        result[date] = (wall_time(astro.get("sunrise")), wall_time(astro.get("sunset")))
    return result


def is_day(time_key, astro):
    date, clock = time_key[:10], time_key[11:16]
    rise, setting = astro.get(date, (None, None))
    if rise and setting:
        return 1 if rise[11:16] <= clock < setting[11:16] else 0
    hour = int(clock[:2]) if clock[:2].isdigit() else 12
    return 1 if 6 <= hour < 18 else 0


def build(request, current_payload, hourly, daily, timezone=None, fallback_offset=None):
    latitude = request["latitude"]
    longitude = request["longitude"]

    days = daily.get("days") or []
    astro = astro_by_date(days)
    if not days:
        fail("QWeather returned no daily forecast")

    current_time = wall_time(current_payload.get("validTime"))
    condition = current_payload.get("condition") or {}
    wind = current_payload.get("wind") or {}
    humidity = current_payload.get("humidity")

    hourly_out = {
        "time": [],
        "temperature_2m": [],
        "apparent_temperature": [],
        "relative_humidity_2m": [],
        "dew_point_2m": [],
        "weather_code": [],
        "precipitation_probability": [],
        "wind_speed_10m": [],
        "surface_pressure": [],
        "visibility": [],
        "uv_index": [],
        "is_day": [],
    }
    for hour in hourly.get("hours") or []:
        time_key = wall_time(hour.get("forecastTime"))
        if not time_key:
            continue
        hour_wind = hour.get("wind") or {}
        hour_precip = hour.get("precipitation") or {}
        hour_humidity = hour.get("humidity")
        hourly_out["time"].append(time_key)
        hourly_out["temperature_2m"].append(number(hour.get("temperature")))
        hourly_out["apparent_temperature"].append(number(hour.get("feelsLike")))
        hourly_out["relative_humidity_2m"].append(
            round(hour_humidity * 100, 1) if isinstance(hour_humidity, (int, float)) else None
        )
        hourly_out["dew_point_2m"].append(number(hour.get("dewPoint")))
        hourly_out["weather_code"].append(wmo_code(hour.get("condition")))
        hour_probability = hour_precip.get("probability")
        hourly_out["precipitation_probability"].append(
            round(hour_probability * 100) if isinstance(hour_probability, (int, float)) else None
        )
        hour_speed = number(hour_wind.get("speed"))
        hourly_out["wind_speed_10m"].append(round(hour_speed * 3.6, 1) if hour_speed is not None else None)
        hourly_out["surface_pressure"].append(number(hour.get("pressure")))
        hourly_out["visibility"].append(number(hour.get("visibility")))
        hourly_out["uv_index"].append(number(hour.get("uvIndex")))
        hourly_out["is_day"].append(is_day(time_key, astro))

    if not hourly_out["time"]:
        fail("QWeather returned no hourly forecast")

    # Some accounts start the hourly series at the next hour; keep current in it.
    if current_time is None or current_time[:13] not in {t[:13] for t in hourly_out["time"]}:
        current_time = hourly_out["time"][0]
        first_hour = (hourly.get("hours") or [{}])[0]
        condition = first_hour.get("condition") or condition
        wind = first_hour.get("wind") or wind
        humidity = first_hour.get("humidity", humidity)

    current = {
        "time": current_time,
        "temperature_2m": number(current_payload.get("temperature")),
        "apparent_temperature": number(current_payload.get("feelsLike")),
        "relative_humidity_2m": (
            round(humidity * 100, 1) if isinstance(humidity, (int, float)) else None
        ),
        "is_day": is_day(current_time, astro),
        "weather_code": wmo_code(condition),
        "surface_pressure": number(current_payload.get("pressure")),
        "wind_speed_10m": (
            round(number(wind.get("speed")) * 3.6, 1)
            if number(wind.get("speed")) is not None
            else None
        ),
        "wind_direction_10m": number((wind.get("direction") or {}).get("degree")),
    }

    daily_times = []
    daily_out = {
        "time": [],
        "sunrise": [],
        "sunset": [],
        "moonrise": [],
        "moonset": [],
        "temperature_2m_max": [],
        "temperature_2m_min": [],
        "weather_code": [],
        "precipitation_probability_max": [],
    }
    for day in days:
        start = wall_time(day.get("forecastStartTime")) or ""
        date = start[:10]
        if not date:
            continue
        day_astro = day.get("astro") or {}
        daytime = day.get("daytime") or {}
        nighttime = day.get("nighttime") or {}
        day_condition = daytime.get("condition") or nighttime.get("condition")
        day_probability = (daytime.get("precipitation") or {}).get("probability")
        night_probability = (nighttime.get("precipitation") or {}).get("probability")
        probabilities = [
            value
            for value in (day_probability, night_probability)
            if isinstance(value, (int, float))
        ]
        daily_times.append(date)
        daily_out["time"].append(date)
        daily_out["sunrise"].append(wall_time(day_astro.get("sunrise")) or "")
        daily_out["sunset"].append(wall_time(day_astro.get("sunset")) or "")
        daily_out["moonrise"].append(wall_time(day_astro.get("moonrise")) or "")
        daily_out["moonset"].append(wall_time(day_astro.get("moonset")) or "")
        daily_out["temperature_2m_max"].append(number(day.get("temperatureMax")))
        daily_out["temperature_2m_min"].append(number(day.get("temperatureMin")))
        daily_out["weather_code"].append(wmo_code(day_condition))
        daily_out["precipitation_probability_max"].append(
            round(max(probabilities) * 100) if probabilities else None
        )

    if not daily_times:
        fail("QWeather returned no daily forecast")

    forecast = {
        "latitude": latitude,
        "longitude": longitude,
        "current": current,
        "hourly": hourly_out,
        "daily": daily_out,
    }
    if timezone:
        forecast["timezone"] = timezone
    offset = offset_seconds(current_payload.get("validTime"))
    if offset is None:
        offset = offset_seconds((hourly.get("hours") or [{}])[0].get("forecastTime"))
    if offset is None:
        offset = fallback_offset
    if offset is not None:
        forecast["utc_offset_seconds"] = offset
    return forecast


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        fail("invalid request: expected JSON with latitude and longitude")
    request = parse_request(data)
    latitude = request["latitude"]
    longitude = request["longitude"]

    host, auth, days = credentials()
    base = normalize_base(host)
    if not base:
        fail("invalid QWeather API Host: use the account API Host, e.g. abcd1234.qweatherapi.com")
    headers = auth_headers(auth)

    payloads = fetch_all(base, headers, latitude, longitude, days)
    timezone, fallback_offset = geo_timezone(payloads["geo"])
    print(
        json.dumps(
            build(
                request,
                payloads["current"],
                payloads["hourly"],
                payloads["daily"],
                timezone=timezone,
                fallback_offset=fallback_offset,
            ),
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )


if __name__ == "__main__":
    main()
