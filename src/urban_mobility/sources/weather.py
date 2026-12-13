"""Weather parser: Open-Meteo archive, ERA5 reanalysis, for every city.

Rows come back as `WeatherHourly` in common units: degrees C, mm, km/h, degrees, cm, percent and
hPa. Missing values are None, never 0. ERA5 is a 0.25 degree grid: precipitation is modelled.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from urban_mobility.models import WeatherHourly


def _num(value: Any) -> float | None:
    """Parse numbers that may be padded strings, '-' or 'NA' placeholders."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    text = str(value).strip()
    if text in {"", "-", "--", "NA", "N/A", "null"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


# --- Open-Meteo archive ----------------------------------------------------------------------

OPEN_METEO_HOURLY_FIELDS = (
    "temperature_2m",
    "precipitation",
    "wind_speed_10m",
    "wind_direction_10m",
    "snowfall",
    "relative_humidity_2m",
    "surface_pressure",
)


def open_meteo_params(
    latitude: float, longitude: float, start: str, end: str, model: str = "era5"
) -> dict[str, str]:
    return {
        "latitude": f"{latitude:.4f}",
        "longitude": f"{longitude:.4f}",
        "start_date": start,
        "end_date": end,
        "hourly": ",".join(OPEN_METEO_HOURLY_FIELDS),
        "models": model,
        "timezone": "UTC",
        "wind_speed_unit": "kmh",
    }


def parse_open_meteo(
    payload: dict[str, Any], city: str, source: str, station_id: str
) -> list[WeatherHourly]:
    hourly = payload.get("hourly") or {}
    times = hourly.get("time") or []

    def column(name: str) -> list[Any]:
        values = hourly.get(name)
        return values if isinstance(values, list) else [None] * len(times)

    cols = {name: column(name) for name in OPEN_METEO_HOURLY_FIELDS}
    out: list[WeatherHourly] = []
    for i, stamp in enumerate(times):
        try:
            observed_at = datetime.fromisoformat(stamp).replace(tzinfo=UTC)
        except ValueError:
            continue
        out.append(
            WeatherHourly(
                city=city,
                source=source,
                weather_station_id=station_id,
                observed_at=observed_at,
                temperature_c=_num(cols["temperature_2m"][i]),
                precipitation_mm=_num(cols["precipitation"][i]),
                wind_speed_kmh=_num(cols["wind_speed_10m"][i]),
                wind_direction_deg=_num(cols["wind_direction_10m"][i]),
                snowfall_cm=_num(cols["snowfall"][i]),
                humidity_pct=_num(cols["relative_humidity_2m"][i]),
                pressure_hpa=_num(cols["surface_pressure"][i]),
            )
        )
    return out
