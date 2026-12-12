"""Weather parsers: Met Eireann observations, ECCC climate-hourly, Open-Meteo archive.

Every parser returns `WeatherHourly` rows in common units: degrees C, mm, km/h, degrees, cm,
percent and hPa. Missing values are None, never 0.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from urban_mobility.models import WeatherHourly

KNOTS_TO_KMH = 1.852
MS_TO_KMH = 3.6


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


# --- Met Eireann observations (prodapi.metweb.ie) -------------------------------------------


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return None if text in {"", "-", "NA", "N/A", "ND"} else text


def _wind_to_kmh(value: float | None, unit: str) -> float | None:
    if value is None:
        return None
    return value * {"kmh": 1.0, "knots": KNOTS_TO_KMH, "ms": MS_TO_KMH}[unit]


def parse_met_eireann(
    payload: list[dict[str, Any]],
    city: str,
    source: str,
    station_id: str,
    tz_name: str = "UTC",
    wind_speed_unit: str = "kmh",
) -> list[WeatherHourly]:
    """Rows look like {date: 'dd-mm-yyyy', reportTime: 'HH:MM', temperature: '6', rainfall: ' 0.0 ',
    windSpeed: '4', windDirection: 135, humidity: ' 85 ', pressure: '1021'}. Duplicate hours within
    a payload are collapsed (last wins) because the load step requires unique keys."""
    zone = ZoneInfo(tz_name)
    by_hour: dict[datetime, WeatherHourly] = {}
    for row in payload:
        date_text, time_text = row.get("date"), row.get("reportTime")
        if not date_text or not time_text:
            continue
        try:
            local = datetime.strptime(f"{date_text} {time_text}", "%d-%m-%Y %H:%M")
        except ValueError:
            continue
        observed_at = local.replace(tzinfo=zone).astimezone(UTC)
        by_hour[observed_at] = WeatherHourly(
            city=city,
            source=source,
            weather_station_id=station_id,
            observed_at=observed_at,
            temperature_c=_num(row.get("temperature")),
            precipitation_mm=_num(row.get("rainfall")),
            wind_speed_kmh=_wind_to_kmh(_num(row.get("windSpeed")), wind_speed_unit),
            wind_direction_deg=_num(row.get("windDirection")),
            snowfall_cm=None,
            humidity_pct=_num(row.get("humidity")),
            pressure_hpa=_num(row.get("pressure")),
            condition=_text(row.get("weatherDescription")),
        )
    return [by_hour[k] for k in sorted(by_hour)]


# --- ECCC climate-hourly (api.weather.gc.ca) -------------------------------------------------


def parse_eccc(payload: dict[str, Any], city: str, source: str) -> list[WeatherHourly]:
    """GeoJSON FeatureCollection. UTC_DATE is naive UTC. WIND_DIRECTION is in tens of degrees and
    STATION_PRESSURE in kPa. PRECIP_AMOUNT is often null at airport stations and there is no snow
    field in the hourly collection."""
    by_hour: dict[datetime, WeatherHourly] = {}
    for feature in payload.get("features", []):
        props = feature.get("properties") or {}
        utc_text = props.get("UTC_DATE")
        station_id = props.get("CLIMATE_IDENTIFIER")
        if not utc_text or not station_id:
            continue
        try:
            observed_at = datetime.fromisoformat(utc_text).replace(tzinfo=UTC)
        except ValueError:
            continue
        direction = _num(props.get("WIND_DIRECTION"))
        pressure_kpa = _num(props.get("STATION_PRESSURE"))
        by_hour[observed_at] = WeatherHourly(
            city=city,
            source=source,
            weather_station_id=str(station_id),
            observed_at=observed_at,
            temperature_c=_num(props.get("TEMP")),
            precipitation_mm=_num(props.get("PRECIP_AMOUNT")),
            wind_speed_kmh=_num(props.get("WIND_SPEED")),
            wind_direction_deg=None if direction is None else direction * 10,
            snowfall_cm=None,
            humidity_pct=_num(props.get("RELATIVE_HUMIDITY")),
            pressure_hpa=None if pressure_kpa is None else pressure_kpa * 10,
            condition=_text(props.get("WEATHER_ENG_DESC")),
        )
    return [by_hour[k] for k in sorted(by_hour)]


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


def open_meteo_params(latitude: float, longitude: float, start: str, end: str) -> dict[str, str]:
    return {
        "latitude": f"{latitude:.4f}",
        "longitude": f"{longitude:.4f}",
        "start_date": start,
        "end_date": end,
        "hourly": ",".join(OPEN_METEO_HOURLY_FIELDS),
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
