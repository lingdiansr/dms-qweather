# QWeather for DMS

DMS weather provider backed by [和风天气 (QWeather)](https://www.qweather.com/).
The plugin runs a small Python command, reads QWeather's current, hourly and
daily APIs and returns the Open-Meteo shape the DMS weather service consumes.

## Features

- Realtime conditions, 24-hour hourly forecast and 3–10 day daily forecast.
- API Host and either an API Key or JWT credentials are configured in the DMS GUI.
- Settings strings use `I18n.trFor("qweather", ...)` with English source text and a Simplified Chinese (`zh_CN`) translation.
- Weather codes are mapped to WMO codes for DMS icons.
- Sunrise, sunset, moonrise and moonset come from QWeather.
- Reports the location's IANA `timezone` and UTC offset via QWeather's GeoAPI lookup when available.
- Forecast days are adjustable in the settings page.

## Requirements

- DMS / Dux Shell `>= 2.1.2` (weather plugin providers, `weather.plugins` capability).
- Python 3.9+.
- `python-cryptography` only when using JWT authentication.
- A QWeather account with an API Host and an API KEY or JWT credential.

## Install

### Manually

```bash
mkdir -p ~/.config/dms/plugins/qweather
cp qweather/plugin.json \
   qweather/qweather-weather.py \
   qweather/QWeatherSettings.qml \
   ~/.config/dms/plugins/qweather/
dms ipc call plugins enable qweather
```

### As a local DMS registry

This repository is also a registry: `plugins/lingdiansr-qweather.json` describes the
plugin in `qweather/`.

```bash
dms registry add qweather-local \
  https://github.com/lingdiansr/dms-qweather
dms plugins install qweather
```

The `repo` field points at this GitHub repository, so users can add it directly
as a registry.

## Configure

Open **Settings → Plugins → QWeather** and fill in:

- **Authentication** — `API Key` or `JWT`.
- **API Host** — the account-specific host from the QWeather console, e.g.
  `abcd1234.qweatherapi.com`. Find it under console settings. HTTPS is required;
  an `http://` host is rejected.
- **API Key** — for API Key auth, create an `API KEY` credential in the project.
- **JWT** — for JWT auth, fill Developer ID (`iss`), Project ID (`sub`), Key ID
  (`kid`) and the Ed25519 private key path.
- **Forecast days** — 3–7 on the free subscription; up to 10 on paid plans.

The values are stored in `~/.config/dms/plugin_settings.json` under `qweather`.
Weather refreshes every 15 minutes by default.

### JWT setup

```bash
openssl genpkey -algorithm ED25519 -out ~/.config/dms/qweather-private.pem
openssl pkey -pubout -in ~/.config/dms/qweather-private.pem \
  > ~/.config/dms/qweather-public.pem
```

Upload `qweather-public.pem` as a `JSON Web Token` credential in the QWeather
project, then fill the Key ID and the other fields in the plugin settings. The
private key stays local and is used to sign a 15-minute JWT per lookup.
`python-cryptography` is required for JWT; API Key mode does not need it.

API Key authentication is still supported, but QWeather plans to limit its daily
requests starting 2027; JWT is the recommended long-term choice.

## Notes

- QWeather reports **sea-level pressure**; the plugin exposes it as DMS
  `surface_pressure`. At high altitude this differs from station pressure.
- `localTime=true` is requested, so QWeather returns times on the forecast
  location's wall clock. DMS displays those wall-clock values as-is; the
  current-hour highlight, `is_day`, and sunrise/moon calculations assume the
  machine and the forecast location are in the same time zone.
- The plugin sends `timezone` (IANA name) and `utc_offset_seconds` from
  QWeather's GeoAPI city lookup when available. The lookup is optional: a
  failure omits `timezone` and falls back to the offset in the weather
  timestamps, without failing the forecast.
- Free subscription: 1000 requests/day. One refresh uses four requests
  (current, hourly, daily, and the GeoAPI timezone lookup), so a 15-minute
  refresh costs about 384/day when all four succeed; a failed timezone lookup
  still leaves the three weather requests working.

## Layout

```text
.
├── qweather/                    plugin source
│   ├── QWeatherSettings.qml     auth, API Host, credentials, days settings
│   ├── qweather-weather.py      provider command (stdin/stdout JSON)
│   ├── translations/
│   │   └── zh_CN.json           Simplified Chinese settings strings
│   └── plugin.json              plugin manifest
├── plugins/
│   └── lingdiansr-qweather.json registry metadata
├── tests/
│   └── test_qweather_weather.py offline unit tests
├── LICENSE
└── README.md
```

## Development

```bash
echo '{"latitude":22.55,"longitude":114.07}' | ./qweather/qweather-weather.py
```

The command reads `{"latitude":..., "longitude":...}` on stdin and writes one
Open-Meteo-shaped forecast on stdout. Errors go to stderr and exit non-zero.

Run the unit tests without network access:

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT
