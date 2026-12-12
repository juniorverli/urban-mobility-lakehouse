"""Common bronze models shared by every city.

Each parser normalises its feed into these shapes at the ingestion edge, so everything downstream
(dbt staging onwards) is city-agnostic. All timestamps are timezone-aware UTC.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, field_validator


def _require_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC)


class Station(BaseModel):
    city: str
    source: str
    station_id: str
    name: str | None = None
    lat: float | None = None
    lon: float | None = None
    capacity: int | None = None
    address: str | None = None
    observed_at: datetime  # when the feed said this metadata was current (UTC)

    _utc = field_validator("observed_at")(_require_utc)


class StationStatus(BaseModel):
    """One availability snapshot of one station at one reported time."""

    city: str
    source: str
    station_id: str
    reported_at: datetime  # the station's own last_reported time (UTC)
    fetched_at: datetime | None = None  # when we polled the feed; None for batch history
    bikes_available: int | None = None
    ebikes_available: int | None = None
    docks_available: int | None = None
    bikes_disabled: int | None = None
    is_installed: bool | None = None
    is_renting: bool | None = None
    is_returning: bool | None = None

    _utc = field_validator("reported_at", "fetched_at")(_require_utc)


class WeatherHourly(BaseModel):
    city: str
    source: str
    weather_station_id: str
    observed_at: datetime  # start of the observation hour (UTC)
    temperature_c: float | None = None
    precipitation_mm: float | None = None
    wind_speed_kmh: float | None = None
    wind_direction_deg: float | None = None
    snowfall_cm: float | None = None
    humidity_pct: float | None = None
    pressure_hpa: float | None = None
    condition: str | None = None  # free-text sky/precipitation description where the source has one

    _utc = field_validator("observed_at")(_require_utc)


# Explicit dlt column hints keep the Iceberg schema stable even when a batch has only nulls.
TIMESTAMP = {"data_type": "timestamp", "precision": 6, "timezone": True}


def _hints(
    model: type[BaseModel], overrides: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    return {name: overrides[name] for name in model.model_fields if name in overrides}


STATION_COLUMNS = _hints(
    Station,
    {
        "city": {"data_type": "text", "nullable": False},
        "source": {"data_type": "text", "nullable": False},
        "station_id": {"data_type": "text", "nullable": False},
        "name": {"data_type": "text"},
        "lat": {"data_type": "double"},
        "lon": {"data_type": "double"},
        "capacity": {"data_type": "bigint"},
        "address": {"data_type": "text"},
        "observed_at": TIMESTAMP,
    },
)

STATION_STATUS_COLUMNS = _hints(
    StationStatus,
    {
        "city": {"data_type": "text", "nullable": False},
        "source": {"data_type": "text", "nullable": False},
        "station_id": {"data_type": "text", "nullable": False},
        "reported_at": {**TIMESTAMP, "nullable": False},
        "fetched_at": TIMESTAMP,
        "bikes_available": {"data_type": "bigint"},
        "ebikes_available": {"data_type": "bigint"},
        "docks_available": {"data_type": "bigint"},
        "bikes_disabled": {"data_type": "bigint"},
        "is_installed": {"data_type": "bool"},
        "is_renting": {"data_type": "bool"},
        "is_returning": {"data_type": "bool"},
    },
)

WEATHER_HOURLY_COLUMNS = _hints(
    WeatherHourly,
    {
        "city": {"data_type": "text", "nullable": False},
        "source": {"data_type": "text", "nullable": False},
        "weather_station_id": {"data_type": "text", "nullable": False},
        "observed_at": {**TIMESTAMP, "nullable": False},
        "temperature_c": {"data_type": "double"},
        "precipitation_mm": {"data_type": "double"},
        "wind_speed_kmh": {"data_type": "double"},
        "wind_direction_deg": {"data_type": "double"},
        "snowfall_cm": {"data_type": "double"},
        "humidity_pct": {"data_type": "double"},
        "pressure_hpa": {"data_type": "double"},
        "condition": {"data_type": "text"},
    },
)

STATION_KEY = ("city", "source", "station_id")
STATION_STATUS_KEY = ("city", "source", "station_id", "reported_at")
WEATHER_HOURLY_KEY = ("city", "source", "weather_station_id", "observed_at")
