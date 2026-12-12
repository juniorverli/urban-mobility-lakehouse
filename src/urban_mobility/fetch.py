"""Fetchers: HTTP calls plus the pure parsers. No state, no dlt."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import httpx

from urban_mobility.cities import (
    CityConfig,
    EcccWeather,
    GbfsFeed,
    MetEireannWeather,
    OpenMeteoWeather,
    SmartDublinHistory,
)
from urban_mobility.http import get_json
from urban_mobility.models import Station, StationStatus, WeatherHourly
from urban_mobility.sources import gbfs, smartdublin, weather

ECCC_PAGE_SIZE = 1000
OPEN_METEO_CHUNK_DAYS = 90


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
    with client.stream("GET", url, timeout=httpx.Timeout(300.0, connect=15.0)) as response:
        response.raise_for_status()
        yield from smartdublin.parse_history_rows(
            response.iter_lines(), city.city, feed.source, feed.timestamp_tz
        )


def fetch_met_eireann(
    client: httpx.Client, city: CityConfig, source: MetEireannWeather
) -> list[WeatherHourly]:
    rows: list[WeatherHourly] = []
    for window in source.windows:
        url = f"{source.api_base_url}/{source.station_slug}/{window}"
        payload = get_json(client, url)
        rows.extend(
            weather.parse_met_eireann(
                payload,
                city.city,
                source.source,
                source.station_slug,
                source.timestamp_tz,
                source.wind_speed_unit,
            )
        )
    unique = {r.observed_at: r for r in rows}
    return [unique[k] for k in sorted(unique)]


def fetch_eccc(
    client: httpx.Client, city: CityConfig, source: EcccWeather, begin: date, end: date
) -> list[WeatherHourly]:
    """Pull [begin, end] by UTC hour. The API's `datetime` filter applies to LOCAL_DATE, so the
    request is widened by one day on each side and trimmed on UTC_DATE afterwards."""
    start_utc = datetime(begin.year, begin.month, begin.day, tzinfo=UTC)
    end_utc = datetime(end.year, end.month, end.day, tzinfo=UTC) + timedelta(days=1)
    window = (
        f"{(begin - timedelta(days=1)).isoformat()}T00:00:00Z/"
        f"{(end + timedelta(days=1)).isoformat()}T23:59:59Z"
    )
    url = f"{source.api_base_url}/collections/climate-hourly/items"
    rows: list[WeatherHourly] = []
    offset = 0
    while True:
        payload = get_json(
            client,
            url,
            params={
                "f": "json",
                "CLIMATE_IDENTIFIER": source.climate_identifier,
                "datetime": window,
                "sortby": "UTC_DATE",
                "limit": ECCC_PAGE_SIZE,
                "offset": offset,
            },
        )
        page = weather.parse_eccc(payload, city.city, source.source)
        rows.extend(page)
        returned = int(payload.get("numberReturned") or len(payload.get("features", [])))
        if returned < ECCC_PAGE_SIZE:
            break
        offset += ECCC_PAGE_SIZE
    return [r for r in rows if start_utc <= r.observed_at < end_utc]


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
            ),
        )
        rows.extend(weather.parse_open_meteo(payload, city.city, source.source, station_id))
        chunk_begin = chunk_end + timedelta(days=1)
    # The tail of the range can come back empty while the archive catches up; drop those hours.
    return [r for r in rows if r.temperature_c is not None]
