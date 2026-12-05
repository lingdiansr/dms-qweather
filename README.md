# QWeather for DMS

DMS weather provider backed by [和风天气 (QWeather)](https://www.qweather.com/).
The plugin runs a small Python command, reads QWeather's current, hourly and
daily APIs and returns the Open-Meteo shape the DMS weather service consumes.

## Features

- Realtime conditions, 24-hour hourly forecast and 3–10 day daily forecast.
- API Host and API Key are configured in the DMS GUI.
- Weather codes are mapped to WMO codes for DMS icons.
- Sunrise, sunset, moonrise and moonset come from QWeather.
- Forecast days are adjustable in the settings page.

## Requirements

- DMS / Dux Shell `>= 2.1.2` (weather plugin providers, `weather.plugins` capability).
- Python 3.9+ (standard library only).
- A QWeather account with an API Host and an API KEY credential.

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

This repository is also a registry: `plugins/ldsr-qweather.json` describes the
plugin in `qweather/`.

```bash
dms registry add qweather-local \
  file:///home/ldsr/code/Other/dms-qweather
dms plugins install qweather
```

The `repo` field currently uses the local path above. Replace it with the public
GitHub URL after pushing, then users can add the repository as a registry.

## Configure

Open **Settings → Plugins → QWeather** and fill in:

- **API Host** — the account-specific host from the QWeather console, e.g.
  `abcd1234.qweatherapi.com`. Find it under console settings.
- **API Key** — create an `API KEY` credential in the project.
- **Forecast days** — 3–7 on the free subscription; up to 10 on paid plans.

The values are stored in `~/.config/dms/plugin_settings.json` under `qweather`.
Weather refreshes every 15 minutes by default.

The provider uses `X-QW-Api-Key`. QWeather recommends JWT, but API KEY keeps the
plugin dependency-free; QWeather plans to limit API KEY daily requests starting
2027. Create an API KEY credential as a fallback if JWT is preferred elsewhere.

## Notes

- QWeather reports **sea-level pressure**; the plugin exposes it as DMS
  `surface_pressure`. At high altitude this differs from station pressure.
- `localTime=true` is requested, so times are the forecast location's local wall
  clock. Like other DMS providers, the shell renders them on the machine's
  local clock, which is correct when both are in the same time zone.
- Free subscription: 1000 requests/day. One refresh uses three requests
  (current, hourly, daily), so a 15-minute refresh costs about 288/day.

## Layout

```text
.
├── qweather/                    plugin source
│   ├── QWeatherSettings.qml     API Host / API Key / days settings page
│   ├── qweather-weather.py      provider command (stdin/stdout JSON)
│   └── plugin.json              plugin manifest
├── plugins/
│   └── ldsr-qweather.json       registry metadata
├── LICENSE
└── README.md
```

## Development

```bash
echo '{"latitude":22.55,"longitude":114.07}' | ./qweather/qweather-weather.py
```

The command reads `{"latitude":..., "longitude":...}` on stdin and writes one
Open-Meteo-shaped forecast on stdout. Errors go to stderr and exit non-zero.

## License

MIT
