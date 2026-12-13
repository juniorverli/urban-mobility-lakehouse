"""Fetchers: HTTP calls plus the pure parsers. No state, no dlt."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator, MutableMapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

from urban_mobility.cities import (
    CityConfig,
    CycleCounterFiles,
    GbfsFeed,
    OpenMeteoWeather,
    SmartDublinHistory,
    TripFiles,
)
from urban_mobility.http import get_json
from urban_mobility.models import CycleCount, Station, StationStatus, Trip, WeatherHourly
from urban_mobility.sources import counters, gbfs, smartdublin, trips, weather

OPEN_METEO_CHUNK_DAYS = 90
LONG_TIMEOUT = httpx.Timeout(300.0, connect=15.0)


def _feed_url(client: httpx.Client, feed: GbfsFeed, name: str) -> str:
    discovery = get_json(client, feed.discovery_url)
    urls = gbfs.resolve_feed_urls(discovery, feed.language)
    if name not in urls:
        raise ValueError(f"{feed.source}: GBFS discovery has no {name} feed (has {sorted(urls)})")
    return urls[name]


def fetch_stations(client: httpx.Client, city: CityConfig, feed: GbfsFeed) -> list[Station]:
    url = _feed_url(client, feed, "station_information")
    return gbfs.parse_station_information(get_json(client, url), city.city, feed.source)


def fetch_station_status(
    client: httpx.Client, city: CityConfig, feed: GbfsFeed, fetched_at: datetime | None = None
) -> list[StationStatus]:
    url = _feed_url(client, feed, "station_status")
    payload = get_json(client, url)
    return gbfs.parse_station_status(
        payload, city.city, feed.source, fetched_at or datetime.now(UTC)
    )


def list_history_months(client: httpx.Client, feed: SmartDublinHistory) -> dict[str, str]:
    return smartdublin.list_month_resources(get_json(client, feed.ckan_package_url))


def stream_history_month(
    client: httpx.Client, city: CityConfig, feed: SmartDublinHistory, url: str
) -> Iterator[StationStatus]:
    """Stream one month's CSV. Monthly files are roughly 80 MB, so lines are never held at once."""
    with client.stream("GET", url, timeout=LONG_TIMEOUT) as response:
        response.raise_for_status()
        yield from smartdublin.parse_history_rows(
            response.iter_lines(), city.city, feed.source, feed.timestamp_tz
        )


def download(client: httpx.Client, url: str, destination: Path) -> int:
    """Stream `url` to a file on disk (never into memory) and return the byte count."""
    size = 0
    with client.stream("GET", url, timeout=LONG_TIMEOUT) as response:
        response.raise_for_status()
        with destination.open("wb") as handle:
            for chunk in response.iter_bytes(1 << 20):
                handle.write(chunk)
                size += len(chunk)
    return size


def stream_trips(
    client: httpx.Client,
    city: CityConfig,
    feed: TripFiles,
    url: str,
    stats: MutableMapping[str, int],
) -> Iterator[Trip]:
    """One period of trips. Monthly CSVs are streamed line by line. A yearly zip needs random access
    to read, so it is saved to a temporary file first and its members are read one at a time; the
    rows are never held in memory all at once."""
    if feed.container == "csv":
        with client.stream("GET", url, timeout=LONG_TIMEOUT) as response:
            response.raise_for_status()
            yield from trips.parse_trips(
                feed.layout, response.iter_lines(), city.city, feed.source, feed.timestamp_tz, stats
            )
        return
    with tempfile.TemporaryDirectory(prefix="trips-") as tmp:
        archive = Path(tmp) / "trips.zip"
        download(client, url, archive)
        for _name, lines in trips.zip_csv_members(archive):
            yield from trips.parse_trips(
                feed.layout, lines, city.city, feed.source, feed.timestamp_tz, stats
            )


def fetch_cycle_counts(
    client: httpx.Client, city: CityConfig, feed: CycleCounterFiles, url: str
) -> list[CycleCount]:
    """One yearly counter CSV (under 1 MB)."""
    response = client.get(url, timeout=httpx.Timeout(60.0, connect=15.0))
    response.raise_for_status()
    return list(
        counters.parse_cycle_counts(
            response.text.splitlines(), city.city, feed.source, feed.timestamp_tz
        )
    )


def fetch_open_meteo(
    client: httpx.Client, city: CityConfig, source: OpenMeteoWeather, begin: date, end: date
) -> list[WeatherHourly]:
    station_id = f"{source.latitude:.4f},{source.longitude:.4f}"
    rows: list[WeatherHourly] = []
    chunk_begin = begin
    while chunk_begin <= end:
        chunk_end = min(end, chunk_begin + timedelta(days=OPEN_METEO_CHUNK_DAYS - 1))
        payload = get_json(
            client,
            source.api_base_url,
            params=weather.open_meteo_params(
                source.latitude,
                source.longitude,
                chunk_begin.isoformat(),
                chunk_end.isoformat(),
                source.model,
            ),
        )
        rows.extend(weather.parse_open_meteo(payload, city.city, source.source, station_id))
        chunk_begin = chunk_end + timedelta(days=1)
    # The tail of the range can come back empty while the archive catches up; drop those hours.
    return [r for r in rows if r.temperature_c is not None]
