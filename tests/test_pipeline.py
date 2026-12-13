"""Offline pipeline tests: fake HTTP transport, dlt extract only (no catalog, no containers).

They check the incremental state logic end to end through dlt: a second run against an unchanged
feed or finished file extracts nothing new, a failing source is reported without stopping the
others, and the trip, counter and weather resources produce the expected tables.
"""

import io
import json
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path

import dlt
import httpx
import pytest

from urban_mobility.cities import load_cities
from urban_mobility.pipeline import RunReport, build_source

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


class Feeds:
    """Mutable fake of the upstream HTTP world."""

    def __init__(self, fixtures: Path):
        self.fixtures = fixtures
        self.status = json.loads((fixtures / "dublin_gbfs_station_status.json").read_text())
        self.info = json.loads((fixtures / "dublin_gbfs_station_information.json").read_text())
        self.fail_status = False
        self.fail_trips = False
        self.weather_requests: list[dict[str, str]] = []
        self.trip_downloads = 0

    def _zip(self, members: dict[str, str]) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, fixture in members.items():
                archive.write(self.fixtures / fixture, name)
        return buffer.getvalue()

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("gbfs/gbfs.json"):
            base = "https://api.cyclocity.fr/contracts/dublin/gbfs/v2"
            feeds = [
                {"name": "station_status", "url": f"{base}/station_status.json"},
                {"name": "station_information", "url": f"{base}/station_information.json"},
            ]
            return httpx.Response(200, json={"data": {"fr": {"feeds": feeds}}})
        if url.endswith("station_status.json"):
            return (
                httpx.Response(503) if self.fail_status else httpx.Response(200, json=self.status)
            )
        if url.endswith("station_information.json"):
            return httpx.Response(200, json=self.info)
        if "archive-api.open-meteo.com" in url:
            params = dict(request.url.params)
            self.weather_requests.append(params)
            return httpx.Response(200, json=_open_meteo_payload(params))
        if "/trips/" in url or "ridership" in url or "recorridos" in url:
            self.trip_downloads += 1
            if self.fail_trips:
                return httpx.Response(500)
            if url.endswith("/2025/12.csv"):
                return httpx.Response(
                    200, content=(self.fixtures / "trips_oslo_sample.csv").read_bytes()
                )
            if url.endswith("bikeshare-ridership-2025.zip"):
                return httpx.Response(
                    200,
                    content=self._zip(
                        {
                            "bikeshare_2025_03.csv": "trips_toronto_2025_sample.csv",
                            "bikeshare_2025_04.csv": "trips_toronto_2022_sample.csv",
                        }
                    ),
                )
            if url.endswith("recorridos-realizados-2025.zip"):
                return httpx.Response(
                    200, content=self._zip({"recorridos.csv": "trips_buenos_aires_sample.csv"})
                )
            return httpx.Response(404)
        if url.endswith("cycle-counts-1-jan-31-december-2025.csv"):
            return httpx.Response(
                200, content=(self.fixtures / "cycle_counts_dcc_sample.csv").read_bytes()
            )
        return httpx.Response(404)


def _open_meteo_payload(params: dict[str, str]) -> dict:
    begin = date.fromisoformat(params["start_date"])
    end = date.fromisoformat(params["end_date"])
    times = []
    day = begin
    while day <= end:
        times += [f"{day.isoformat()}T{h:02d}:00" for h in range(24)]
        day = date.fromordinal(day.toordinal() + 1)
    n = len(times)
    return {
        "hourly": {
            "time": times,
            "temperature_2m": [5.0] * n,
            "precipitation": [0.0] * n,
            "wind_speed_10m": [10.0] * n,
            "wind_direction_10m": [180] * n,
            "snowfall": [0.0] * n,
            "relative_humidity_2m": [80] * n,
            "surface_pressure": [1000.0] * n,
        }
    }


def _cities(cities_dir, only):
    """Real city configs, with the window cut to one December so fixtures line up."""
    cities = load_cities(cities_dir, only=only)
    for city in cities:
        city.weather[0].start_date = date(2025, 12, 1)
        city.weather[0].end_date = date(2025, 12, 31)
        for feed in city.trip_feeds:
            feed.start_month = feed.end_month = "2025-12"
        for counter in city.counters:
            counter.files = [f for f in counter.files if f.period == "2025"]
    return cities


def _counts(info) -> dict[str, int]:
    counts: dict[str, int] = {}
    for package in info.metrics.values():
        for table, metrics in package[0]["table_metrics"].items():
            counts[table] = counts.get(table, 0) + metrics.items_count
    return counts


@pytest.fixture
def run(tmp_path, fixtures, cities_dir, monkeypatch):
    monkeypatch.setattr("urban_mobility.http.time.sleep", lambda _s: None)
    feeds = Feeds(fixtures)

    def go(only: list[str], parts: set[str], pipeline_name: str = "test_urban_mobility"):
        cities = _cities(cities_dir, only)
        pipeline = dlt.pipeline(
            pipeline_name=pipeline_name,
            pipelines_dir=str(tmp_path / "pipelines"),
            destination=dlt.destinations.filesystem(bucket_url=str(tmp_path / "bucket")),
            dataset_name="bronze",
        )
        report = RunReport()
        source = build_source(
            cities,
            parts,
            report,
            client_factory=lambda: httpx.Client(transport=httpx.MockTransport(feeds.handler)),
            now=lambda: NOW,
        )
        return _counts(pipeline.extract(source)), report

    return go, feeds


def test_second_run_extracts_no_duplicate_snapshots(run):
    go, _ = run
    first, report = go(["dublin"], {"status"})
    assert report.errors == []
    assert first["station_status"] == 3
    second, _ = go(["dublin"], {"status"})
    assert second.get("station_status", 0) == 0


def test_only_changed_station_is_extracted(run):
    go, feeds = run
    go(["dublin"], {"status"})
    feeds.status["data"]["stations"][1]["last_reported"] += 300
    feeds.status["data"]["stations"][1]["num_bikes_available"] = 4
    counts, _ = go(["dublin"], {"status"})
    assert counts["station_status"] == 1


def test_failing_feed_is_reported_not_raised(run):
    go, feeds = run
    feeds.fail_status = True
    counts, report = go(["dublin"], {"status", "station"})
    assert counts.get("station_status", 0) == 0
    assert counts["station"] == 3
    assert any("status dublin/dublinbikes_gbfs" in e for e in report.errors)


def test_cities_with_trip_files_do_not_poll_availability(run):
    go, feeds = run
    counts, report = go(["oslo"], {"status"})
    assert counts == {} and report.errors == []


def test_weather_window_is_bounded_and_rerun_only_refreshes_the_overlap(run):
    go, feeds = run
    first, report = go(["oslo"], {"weather"})
    assert report.errors == []
    assert first["weather_hourly"] == 31 * 24  # all of December, nothing after end_date
    assert all(r["models"] == "era5" for r in feeds.weather_requests)
    assert max(r["end_date"] for r in feeds.weather_requests) == "2025-12-31"
    feeds.weather_requests.clear()
    second, _ = go(["oslo"], {"weather"})
    # Resumes from the last loaded hour minus the 10 day overlap, never earlier, never later.
    assert [(r["start_date"], r["end_date"]) for r in feeds.weather_requests] == [
        ("2025-12-21", "2025-12-31")
    ]
    assert second["weather_hourly"] == 11 * 24


def test_monthly_trip_file_loads_once(run):
    go, feeds = run
    first, report = go(["oslo"], {"trips"})
    assert report.errors == []
    assert first["trip"] == 4
    second, _ = go(["oslo"], {"trips"})
    assert second.get("trip", 0) == 0
    assert feeds.trip_downloads == 1  # the finished period is not downloaded again


def test_yearly_zip_loads_every_csv_member(run):
    go, _ = run
    counts, report = go(["toronto"], {"trips"})
    assert report.errors == []
    assert counts["trip"] == 4 + 2


def test_buenos_aires_zip_loads_without_rider_columns(run):
    go, _ = run
    counts, report = go(["buenos_aires"], {"trips"})
    assert report.errors == []
    assert counts["trip"] == 3


def test_failed_trip_download_is_reported_and_retried(run):
    go, feeds = run
    feeds.fail_trips = True
    counts, report = go(["oslo"], {"trips"})
    assert counts.get("trip", 0) == 0
    assert any("trips oslo|oslo_bysykkel_trips 2025-12" in e for e in report.errors)
    feeds.fail_trips = False
    counts, report = go(["oslo"], {"trips"})
    assert report.errors == [] and counts["trip"] == 4


def test_cycle_counter_file_loads_once(run):
    go, feeds = run
    first, report = go(["dublin"], {"counters"})
    assert report.errors == []
    assert first["cycle_count_hourly"] > 0
    second, _ = go(["dublin"], {"counters"})
    assert second.get("cycle_count_hourly", 0) == 0


def test_full_load_into_a_local_iceberg_catalog_is_idempotent(
    tmp_path, fixtures, cities_dir, monkeypatch
):
    """Runs extract, normalize and load for real with dlt's fallback SQLite Iceberg catalog on local
    disk (no Polaris), for one trip city and for Dublin. It proves the column hints produce valid
    Iceberg tables and that a second run adds no rows. Polaris itself is only exercised in the
    stack."""
    from dlt.common.libs.pyiceberg import get_iceberg_tables

    monkeypatch.setattr("urban_mobility.http.time.sleep", lambda _s: None)
    feeds = Feeds(fixtures)
    cities = _cities(cities_dir, ["dublin", "oslo"])
    for city in cities:
        city.bike_share = [f for f in city.bike_share if f.type != "smartdublin_csv"]
        city.gbfs_feeds  # noqa: B018 - the property must keep working after the edit
    # The fake serves Dublin's GBFS only; Oslo's station feed would 404 and is reported, so skip it.
    pipeline = dlt.pipeline(
        pipeline_name="test_full_load",
        pipelines_dir=str(tmp_path / "pipelines"),
        destination=dlt.destinations.filesystem(bucket_url=str(tmp_path / "bucket")),
        dataset_name="bronze",
    )

    def run_once() -> RunReport:
        report = RunReport()
        source = build_source(
            cities,
            {"status", "trips", "counters", "weather"},
            report,
            client_factory=lambda: httpx.Client(transport=httpx.MockTransport(feeds.handler)),
            now=lambda: NOW,
        )
        pipeline.run(source)
        return report

    def row_counts() -> dict[str, int]:
        tables = get_iceberg_tables(pipeline)
        return {name: table.scan().to_arrow().num_rows for name, table in tables.items()}

    assert run_once().errors == []
    first = row_counts()
    run_once()
    second = row_counts()
    assert first["station_status"] == second["station_status"] == 3
    assert first["trip"] == second["trip"] == 4
    assert first["cycle_count_hourly"] == second["cycle_count_hourly"] > 0
    # Weather is an upsert: two cities, one December each, unchanged by the rerun.
    assert first["weather_hourly"] == second["weather_hourly"] == 2 * 31 * 24
    trip_schema = get_iceberg_tables(pipeline)["trip"].schema()
    assert {f.name for f in trip_schema.fields} >= {"trip_id", "started_at", "start_station_id"}
    assert not {"user_id", "id_usuario", "gender", "genero"} & {f.name for f in trip_schema.fields}
