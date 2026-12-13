"""City configuration: one YAML file per city, validated into typed models.

The ingestion code never mentions a city by name. A city is a set of bike-share sources (trip
files, or availability feeds when no trips are published), optional cycle counters and one weather
source, described in `cities/<city>.yaml`.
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
    """A live GBFS feed. Station status is a snapshot, not a trip log.

    Stations are always loaded from it. Availability snapshots are polled only when `poll_status`
    is set: that is how Dublin's usage is estimated. Cities with trip files do not need it.
    """

    type: Literal["gbfs"] = "gbfs"
    source: str = Field(pattern=CITY_ID_PATTERN)
    discovery_url: str
    language: str = "en"
    poll_status: bool = False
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
    end_month: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    max_months_per_run: int = Field(default=1, ge=1, le=12)
    license: str
    attribution: str

    _https = field_validator("ckan_package_url")(_check_https)
    _tz = field_validator("timestamp_tz")(_check_timezone)


class TripFiles(_Strict):
    """Published trip files: one zip per year (`zip`) or one CSV per month (`csv`).

    `layout` names the column mapping (see `sources/trips.py`). `url_template` takes `{year}` and,
    for monthly files, `{month}`. Times without an offset are read in `timestamp_tz`.
    """

    type: Literal["trips_csv"] = "trips_csv"
    source: str = Field(pattern=CITY_ID_PATTERN)
    layout: Literal["toronto", "oslo", "buenos_aires"]
    container: Literal["zip", "csv"]
    url_template: str
    start_month: str = Field(pattern=r"^\d{4}-\d{2}$")
    end_month: str = Field(pattern=r"^\d{4}-\d{2}$")
    timestamp_tz: str = "UTC"
    max_periods_per_run: int = Field(default=2, ge=1, le=36)
    license: str
    attribution: str

    _https = field_validator("url_template")(_check_https)
    _tz = field_validator("timestamp_tz")(_check_timezone)

    @model_validator(mode="after")
    def _template_matches_container(self) -> TripFiles:
        if "{year}" not in self.url_template:
            raise ValueError("url_template needs {year}")
        if self.container == "csv" and "{month}" not in self.url_template:
            raise ValueError("monthly files need {month} in url_template")
        if self.end_month < self.start_month:
            raise ValueError("end_month is before start_month")
        return self

    def periods(self) -> dict[str, str]:
        """{period key: url}. A zip period is a year (`2024`), a csv period a month (`2024-05`)."""
        first_year, first_month = (int(x) for x in self.start_month.split("-"))
        last_year, last_month = (int(x) for x in self.end_month.split("-"))
        found: dict[str, str] = {}
        if self.container == "zip":
            for year in range(first_year, last_year + 1):
                found[f"{year}"] = self.url_template.format(year=year)
            return found
        year, month = first_year, first_month
        while (year, month) <= (last_year, last_month):
            found[f"{year}-{month:02d}"] = self.url_template.format(year=year, month=f"{month:02d}")
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        return found


BikeFeed = Annotated[GbfsFeed | SmartDublinHistory | TripFiles, Field(discriminator="type")]


class CounterFile(_Strict):
    period: str = Field(pattern=r"^\d{4}$")
    url: str

    _https = field_validator("url")(_check_https)


class CycleCounterFiles(_Strict):
    """Wide CSVs of hourly cycle counts (Dublin City Council counters). Not bike share."""

    type: Literal["cycle_counts_csv"] = "cycle_counts_csv"
    source: str = Field(pattern=CITY_ID_PATTERN)
    files: list[CounterFile] = Field(min_length=1)
    timestamp_tz: str = "Europe/Dublin"
    license: str
    attribution: str

    _tz = field_validator("timestamp_tz")(_check_timezone)


class OpenMeteoWeather(_Strict):
    """ERA5 reanalysis from the Open-Meteo archive: the one weather source for every city.

    ERA5 is a 0.25 degree grid, so precipitation is modelled, not gauged. The archive trails real
    time by about six days. `end_date` closes the analysis window.
    """

    type: Literal["open_meteo"] = "open_meteo"
    source: str = Field(pattern=CITY_ID_PATTERN)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    api_base_url: str = "https://archive-api.open-meteo.com/v1/archive"
    model: Literal["era5"] = "era5"
    start_date: date
    end_date: date
    end_lag_days: int = Field(default=6, ge=0)
    # Days re-fetched on every run, because ERA5T values are revised after a few weeks.
    overlap_days: int = Field(default=10, ge=0)
    license: str
    attribution: str

    _https = field_validator("api_base_url")(_check_https)

    @model_validator(mode="after")
    def _window(self) -> OpenMeteoWeather:
        if self.end_date < self.start_date:
            raise ValueError("end_date is before start_date")
        return self


WeatherSource = OpenMeteoWeather


class CityConfig(_Strict):
    city: str = Field(pattern=CITY_ID_PATTERN)
    name: str
    country: str = Field(pattern=r"^[A-Z]{2}$")
    timezone: str
    hemisphere: Literal["north", "south"]
    wave: Literal[1, 2] = 1
    bike_share: list[BikeFeed] = Field(min_length=1)
    counters: list[CycleCounterFiles] = []
    weather: list[WeatherSource] = Field(min_length=1, max_length=1)

    _tz = field_validator("timezone")(_check_timezone)

    @model_validator(mode="after")
    def _consistent(self) -> CityConfig:
        names = (
            [f.source for f in self.bike_share]
            + [c.source for c in self.counters]
            + [w.source for w in self.weather]
        )
        dupes = {n for n in names if names.count(n) > 1}
        if dupes:
            raise ValueError(f"duplicate source names in {self.city}: {sorted(dupes)}")
        latitude = self.weather[0].latitude
        if (latitude < 0) != (self.hemisphere == "south"):
            raise ValueError(f"{self.city}: hemisphere {self.hemisphere} contradicts latitude")
        return self

    @property
    def gbfs_feeds(self) -> list[GbfsFeed]:
        return [f for f in self.bike_share if isinstance(f, GbfsFeed)]

    @property
    def history_feeds(self) -> list[SmartDublinHistory]:
        return [f for f in self.bike_share if isinstance(f, SmartDublinHistory)]

    @property
    def trip_feeds(self) -> list[TripFiles]:
        return [f for f in self.bike_share if isinstance(f, TripFiles)]

    @property
    def measurement(self) -> str:
        """`trips` when the city has trip files, else usage is estimated from availability."""
        return "trips" if self.trip_feeds else "estimated_from_availability"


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
