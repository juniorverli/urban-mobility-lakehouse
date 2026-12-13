"""The single, city-agnostic dlt pipeline.

Resources loop over the configured cities; nothing here knows which cities exist. Iceberg tables
(`bronze.station`, `bronze.station_status`, `bronze.trip`, `bronze.cycle_count_hourly`,
`bronze.weather_hourly`) are written straight into the Polaris catalog through dlt's filesystem
destination with `table_format="iceberg"`.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import dlt
import httpx

from urban_mobility import fetch, incremental
from urban_mobility.cities import CityConfig, OpenMeteoWeather
from urban_mobility.dlt_config import apply_catalog_config, filesystem_destination
from urban_mobility.http import make_client
from urban_mobility.models import (
    CYCLE_COUNT_COLUMNS,
    STATION_COLUMNS,
    STATION_KEY,
    STATION_STATUS_COLUMNS,
    TRIP_COLUMNS,
    WEATHER_HOURLY_COLUMNS,
    WEATHER_HOURLY_KEY,
)
from urban_mobility.settings import Settings

log = logging.getLogger(__name__)

PARTS = ("station", "status", "history", "trips", "counters", "weather")
BATCH_SIZE = 50_000
UPSERT = {"disposition": "merge", "strategy": "upsert"}


@dataclass
class RunReport:
    """Collects per-feed failures so one broken feed does not stop the others."""

    errors: list[str] = field(default_factory=list)

    def record(self, where: str, exc: Exception) -> None:
        message = f"{where}: {type(exc).__name__}: {exc}"
        log.warning("ingest error: %s", message)
        self.errors.append(message)


def _dump(rows: list[Any]) -> list[dict[str, Any]]:
    return [r.model_dump() for r in rows]


def build_source(
    cities: list[CityConfig],
    parts: set[str],
    report: RunReport,
    client_factory: Callable[[], httpx.Client] = make_client,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Any:
    @dlt.resource(
        name="station",
        table_name="station",
        write_disposition=UPSERT,
        primary_key=STATION_KEY,
        columns=STATION_COLUMNS,
        table_format="iceberg",
    )
    def station() -> Iterator[list[dict[str, Any]]]:
        with client_factory() as client:
            for city in cities:
                for feed in city.gbfs_feeds:
                    try:
                        rows = fetch.fetch_stations(client, city, feed)
                    except Exception as exc:
                        report.record(f"station {city.city}/{feed.source}", exc)
                        continue
                    yield _dump(rows)

    @dlt.resource(
        name="station_status_live",
        table_name="station_status",
        write_disposition="append",
        columns=STATION_STATUS_COLUMNS,
        table_format="iceberg",
    )
    def station_status_live() -> Iterator[list[dict[str, Any]]]:
        state = dlt.current.resource_state()
        cursors: dict[str, str] = state.setdefault("cursors", {})
        with client_factory() as client:
            for city in cities:
                for feed in city.gbfs_feeds:
                    if not feed.poll_status:
                        continue
                    try:
                        rows = fetch.fetch_station_status(client, city, feed, now())
                    except Exception as exc:
                        report.record(f"status {city.city}/{feed.source}", exc)
                        continue
                    fresh, updated = incremental.filter_new_status(rows, cursors)
                    cursors.update(updated)
                    log.info(
                        "%s/%s: %d new of %d snapshots",
                        city.city,
                        feed.source,
                        len(fresh),
                        len(rows),
                    )
                    if fresh:
                        yield _dump(fresh)

    @dlt.resource(
        name="station_status_history",
        table_name="station_status",
        write_disposition="append",
        columns=STATION_STATUS_COLUMNS,
        table_format="iceberg",
    )
    def station_status_history() -> Iterator[list[dict[str, Any]]]:
        state = dlt.current.resource_state()
        completed: dict[str, list[str]] = state.setdefault("completed_months", {})
        with client_factory() as client:
            for city in cities:
                for feed in city.history_feeds:
                    key = f"{city.city}|{feed.source}"
                    try:
                        available = fetch.list_history_months(client, feed)
                    except Exception as exc:
                        report.record(f"history list {key}", exc)
                        continue
                    todo = incremental.months_to_process(
                        available,
                        feed.start_month,
                        completed.get(key, []),
                        feed.max_months_per_run,
                        feed.end_month,
                    )
                    for month in todo:
                        log.info("history %s: loading %s", key, month)
                        batch: list[Any] = []
                        try:
                            for row in fetch.stream_history_month(
                                client, city, feed, available[month]
                            ):
                                batch.append(row)
                                if len(batch) >= BATCH_SIZE:
                                    yield _dump(batch)
                                    batch = []
                            if batch:
                                yield _dump(batch)
                        except Exception as exc:
                            report.record(f"history {key} {month}", exc)
                            break  # keep the month pending; do not mark it completed
                        completed.setdefault(key, []).append(month)

    @dlt.resource(
        name="trip",
        table_name="trip",
        write_disposition="append",
        columns=TRIP_COLUMNS,
        table_format="iceberg",
    )
    def trip() -> Iterator[list[dict[str, Any]]]:
        # Append plus a list of finished periods, not an upsert: a year of Toronto is millions of
        # rows. A period that fails half way stays pending and may load twice; stg_trip
        # de-duplicates on (city, source, trip_id).
        state = dlt.current.resource_state()
        completed: dict[str, list[str]] = state.setdefault("completed_periods", {})
        with client_factory() as client:
            for city in cities:
                for feed in city.trip_feeds:
                    key = f"{city.city}|{feed.source}"
                    available = feed.periods()
                    todo = incremental.months_to_process(
                        available,
                        feed.start_month,
                        completed.get(key, []),
                        feed.max_periods_per_run,
                        feed.end_month,
                    )
                    for period in todo:
                        log.info("trips %s: loading %s", key, period)
                        stats: Counter[str] = Counter()
                        batch: list[Any] = []
                        try:
                            for row in fetch.stream_trips(
                                client, city, feed, available[period], stats
                            ):
                                batch.append(row)
                                if len(batch) >= BATCH_SIZE:
                                    yield _dump(batch)
                                    batch = []
                            if batch:
                                yield _dump(batch)
                        except Exception as exc:
                            report.record(f"trips {key} {period}", exc)
                            break  # keep the period pending; do not mark it completed
                        log.info(
                            "trips %s %s: %d trips, %d unreadable rows skipped",
                            key,
                            period,
                            stats["rows"],
                            stats["skipped"],
                        )
                        if stats["rows"] == 0:
                            report.record(f"trips {key} {period}", ValueError("no readable rows"))
                            break
                        completed.setdefault(key, []).append(period)

    @dlt.resource(
        name="cycle_count_hourly",
        table_name="cycle_count_hourly",
        write_disposition="append",
        columns=CYCLE_COUNT_COLUMNS,
        table_format="iceberg",
    )
    def cycle_count_hourly() -> Iterator[list[dict[str, Any]]]:
        state = dlt.current.resource_state()
        completed: dict[str, list[str]] = state.setdefault("completed_periods", {})
        with client_factory() as client:
            for city in cities:
                for feed in city.counters:
                    key = f"{city.city}|{feed.source}"
                    for file in sorted(feed.files, key=lambda f: f.period):
                        if file.period in completed.get(key, []):
                            continue
                        try:
                            rows = fetch.fetch_cycle_counts(client, city, feed, file.url)
                        except Exception as exc:
                            report.record(f"counters {key} {file.period}", exc)
                            continue
                        if rows:
                            yield _dump(rows)
                        completed.setdefault(key, []).append(file.period)

    @dlt.resource(
        name="weather_hourly",
        table_name="weather_hourly",
        write_disposition=UPSERT,
        primary_key=WEATHER_HOURLY_KEY,
        columns=WEATHER_HOURLY_COLUMNS,
        table_format="iceberg",
    )
    def weather_hourly() -> Iterator[list[dict[str, Any]]]:
        state = dlt.current.resource_state()
        last_seen: dict[str, str] = state.setdefault("last_observed_at", {})
        today = now().date()
        with client_factory() as client:
            for city in cities:
                for src in city.weather:
                    key = f"{city.city}|{src.source}"
                    resume = incremental.read_state_timestamp(last_seen, key)
                    try:
                        batches = _weather_batches(client, city, src, resume, today)
                        for rows in batches:
                            if not rows:
                                continue
                            newest = incremental.newest_observation(rows)
                            if newest is not None:
                                previous = incremental.read_state_timestamp(last_seen, key)
                                if previous is None or newest > previous:
                                    last_seen[key] = incremental.as_state_timestamp(newest)
                            yield _dump(rows)
                    except Exception as exc:
                        report.record(f"weather {key}", exc)

    available: dict[str, Any] = {
        "station": station,
        "status": station_status_live,
        "history": station_status_history,
        "trips": trip,
        "counters": cycle_count_hourly,
        "weather": weather_hourly,
    }
    resources = [available[p] for p in PARTS if p in parts]

    @dlt.source(name="urban_mobility")
    def urban_mobility() -> Any:
        return resources

    return urban_mobility()


def _weather_batches(
    client: httpx.Client,
    city: CityConfig,
    src: OpenMeteoWeather,
    resume: datetime | None,
    today: Any,
) -> Iterator[list[Any]]:
    for begin, end in incremental.iter_windows(
        start_date=src.start_date,
        last_observed=resume,
        today=today,
        overlap_days=src.overlap_days,
        end_lag_days=src.end_lag_days,
        end_date=src.end_date,
    ):
        yield fetch.fetch_open_meteo(client, city, src, begin, end)


def run_ingest(
    settings: Settings,
    cities: list[CityConfig],
    parts: set[str],
) -> RunReport:
    """Run one ingest pass and return the report. Raises only for pipeline-level failures."""
    apply_catalog_config(settings)
    report = RunReport()
    pipeline = dlt.pipeline(
        pipeline_name="urban_mobility",
        destination=filesystem_destination(settings),
        dataset_name=settings.bronze_schema,
    )
    source = build_source(cities, parts, report)
    info = pipeline.run(source)
    log.info("%s", info)
    return report
