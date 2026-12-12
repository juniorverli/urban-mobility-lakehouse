"""City configuration: one YAML file per city, validated into typed models.

The ingestion code never mentions a city by name. A city is a bike-share feed (or two) plus one or
more weather sources, described in `cities/<city>.yaml`.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CITY_ID_PATTERN = r"^[a-z][a-z0-9_]*$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _check_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown timezone: {name}") from exc
    return name


def _check_https(url: str) -> str:
    if not url.startswith("https://"):
        raise ValueError(f"URL must use https: {url}")
    return url


class GbfsFeed(_Strict):
    """A live GBFS feed. Station status is a snapshot, not a trip log."""

    type: Literal["gbfs"] = "gbfs"
    source: str = Field(pattern=CITY_ID_PATTERN)
    discovery_url: str
    language: str = "en"
    license: str
    license_url: str | None = None

    _https = field_validator("discovery_url")(_check_https)


class SmartDublinHistory(_Strict):
    """Monthly CSV files of 5-minute station status, listed by a CKAN package."""

    type: Literal["smartdublin_csv"] = "smartdublin_csv"
    source: str = Field(pattern=CITY_ID_PATTERN)
    ckan_package_url: str
    # How to read the naive `last_reported` strings. Unverified for Smart Dublin: see STATUS.md.
    timestamp_tz: str = "UTC"
    start_month: str = Field(pattern=r"^\d{4}-\d{2}$")
    max_months_per_run: int = Field(default=1, ge=1, le=12)
    license: str

    _https = field_validator("ckan_package_url")(_check_https)
    _tz = field_validator("timestamp_tz")(_check_timezone)


BikeFeed = Annotated[GbfsFeed | SmartDublinHistory, Field(discriminator="type")]


class MetEireannWeather(_Strict):
    type: Literal["met_eireann"] = "met_eireann"
    source: str = Field(pattern=CITY_ID_PATTERN)
    station_slug: str
    station_name: str
    api_base_url: str = "https://prodapi.metweb.ie/observations"
    # Windows exposed by the API. Older data is not available from it.
    windows: list[Literal["yesterday", "today"]] = ["yesterday", "today"]
    timestamp_tz: str = "UTC"
    wind_speed_unit: Literal["kmh", "knots", "ms"] = "kmh"
    priority: int = Field(default=1, ge=1)
    license: str

    _https = field_validator("api_base_url")(_check_https)
    _tz = field_validator("timestamp_tz")(_check_timezone)


class EcccWeather(_Strict):
    type: Literal["eccc"] = "eccc"
    source: str = Field(pattern=CITY_ID_PATTERN)
    climate_identifier: str = Field(pattern=r"^\d{7}$")
    station_name: str
    api_base_url: str = "https://api.weather.gc.ca"
    start_date: date
    priority: int = Field(default=1, ge=1)
    license: str

    _https = field_validator("api_base_url")(_check_https)


class OpenMeteoWeather(_Strict):
    """Gridded reanalysis used to fill history where station files are not available."""

    type: Literal["open_meteo"] = "open_meteo"
    source: str = Field(pattern=CITY_ID_PATTERN)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    api_base_url: str = "https://archive-api.open-meteo.com/v1/archive"
    start_date: date
    # The archive trails real time by a few days.
    end_lag_days: int = Field(default=6, ge=0)
    priority: int = Field(default=2, ge=1)
    license: str

    _https = field_validator("api_base_url")(_check_https)


WeatherSource = Annotated[
    MetEireannWeather | EcccWeather | OpenMeteoWeather, Field(discriminator="type")
]


class CityConfig(_Strict):
    city: str = Field(pattern=CITY_ID_PATTERN)
    name: str
    country: str = Field(pattern=r"^[A-Z]{2}$")
    timezone: str
    wave: Literal[1, 2] = 1
    bike_share: list[BikeFeed] = Field(min_length=1)
    weather: list[WeatherSource] = Field(min_length=1)

    _tz = field_validator("timezone")(_check_timezone)

    @model_validator(mode="after")
    def _unique_sources(self) -> CityConfig:
        names = [f.source for f in self.bike_share] + [w.source for w in self.weather]
        dupes = {n for n in names if names.count(n) > 1}
        if dupes:
            raise ValueError(f"duplicate source names in {self.city}: {sorted(dupes)}")
        return self

    @property
    def gbfs_feeds(self) -> list[GbfsFeed]:
        return [f for f in self.bike_share if isinstance(f, GbfsFeed)]

    @property
    def history_feeds(self) -> list[SmartDublinHistory]:
        return [f for f in self.bike_share if isinstance(f, SmartDublinHistory)]


def load_city(path: Path) -> CityConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    config = CityConfig.model_validate(data)
    if config.city != path.stem:
        raise ValueError(
            f"{path.name}: `city` is {config.city!r} but the file is named {path.stem}"
        )
    return config


def load_cities(
    directory: Path, only: list[str] | None = None, max_wave: int = 1
) -> list[CityConfig]:
    """Load every `*.yaml` in `directory`. `only` restricts to named cities (unknowns fail)."""
    configs = [load_city(p) for p in sorted(directory.glob("*.yaml"))]
    ids = [c.city for c in configs]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate city ids across files")
    if only:
        unknown = sorted(set(only) - set(ids))
        if unknown:
            raise ValueError(f"unknown cities: {unknown}; available: {ids}")
        # Naming a city explicitly overrides the wave filter.
        return [c for c in configs if c.city in only]
    return [c for c in configs if c.wave <= max_wave]
