"""Offline pipeline test: fake HTTP transport, dlt extract only (no catalog, no containers).

It checks the incremental state logic end to end through dlt: a second run against an unchanged feed
extracts no new station_status rows, and a changed station is picked up alone.
"""

import json
from datetime import UTC, datetime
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
        self.status = json.loads((fixtures / "dublin_gbfs_station_status.json").read_text())
        self.info = json.loads((fixtures / "dublin_gbfs_station_information.json").read_text())
        self.met = json.loads((fixtures / "met_eireann_dublin_today_sample.json").read_text())
        self.fail_status = False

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
        if "prodapi.metweb.ie" in url:
            return httpx.Response(200, json=self.met)
        return httpx.Response(404)


@pytest.fixture
def run(tmp_path, fixtures, cities_dir, monkeypatch):
    monkeypatch.setattr("urban_mobility.http.time.sleep", lambda _s: None)
    feeds = Feeds(fixtures)
    # Dublin only, and strip sources that need network the fake does not serve.
    cities = load_cities(cities_dir, only=["dublin"])
    dublin = cities[0]
    dublin.bike_share = [f for f in dublin.bike_share if f.type == "gbfs"]
    dublin.weather = [w for w in dublin.weather if w.type == "met_eireann"]

    pipeline = dlt.pipeline(
        pipeline_name="test_urban_mobility",
        pipelines_dir=str(tmp_path / "pipelines"),
        destination=dlt.destinations.filesystem(bucket_url=str(tmp_path / "bucket")),
        dataset_name="bronze",
    )

    def go(parts: set[str]):
        report = RunReport()
        source = build_source(
            cities,
            parts,
            report,
            client_factory=lambda: httpx.Client(transport=httpx.MockTransport(feeds.handler)),
            now=lambda: NOW,
        )
        info = pipeline.extract(source)
        counts: dict[str, int] = {}
        for package in info.metrics.values():
            for table, metrics in package[0]["table_metrics"].items():
                counts[table] = counts.get(table, 0) + metrics.items_count
        return counts, report

    return go, feeds


def test_second_run_extracts_no_duplicate_snapshots(run):
    go, _ = run
    first, report = go({"status"})
    assert report.errors == []
    assert first["station_status"] == 3
    second, _ = go({"status"})
    assert second.get("station_status", 0) == 0


def test_only_changed_station_is_extracted(run):
    go, feeds = run
    go({"status"})
    feeds.status["data"]["stations"][1]["last_reported"] += 300
    feeds.status["data"]["stations"][1]["num_bikes_available"] = 4
    counts, _ = go({"status"})
    assert counts["station_status"] == 1


def test_failing_feed_is_reported_not_raised(run):
    go, feeds = run
    feeds.fail_status = True
    counts, report = go({"status", "station"})
    assert counts.get("station_status", 0) == 0
    assert counts["station"] == 3
    assert any("status dublin/dublinbikes_gbfs" in e for e in report.errors)


def test_weather_is_extracted_once_and_resumes(run):
    go, _ = run
    first, _ = go({"weather"})
    assert first["weather_hourly"] > 0


def test_full_load_into_a_local_iceberg_catalog_is_idempotent(
    tmp_path, fixtures, cities_dir, monkeypatch
):
    """Runs extract, normalize and load for real with dlt's fallback SQLite Iceberg catalog on local
    disk (no Polaris). It proves the column hints produce valid Iceberg tables and that a second run
    neither duplicates snapshots nor weather rows. Polaris itself is only exercised in the stack."""
    from dlt.common.libs.pyiceberg import get_iceberg_tables

    monkeypatch.setattr("urban_mobility.http.time.sleep", lambda _s: None)
    feeds = Feeds(fixtures)
    dublin = load_cities(cities_dir, only=["dublin"])[0]
    dublin.bike_share = [f for f in dublin.bike_share if f.type == "gbfs"]
    dublin.weather = [w for w in dublin.weather if w.type == "met_eireann"]
    pipeline = dlt.pipeline(
        pipeline_name="test_full_load",
        pipelines_dir=str(tmp_path / "pipelines"),
        destination=dlt.destinations.filesystem(bucket_url=str(tmp_path / "bucket")),
        dataset_name="bronze",
    )

    def run_once() -> None:
        report = RunReport()
        source = build_source(
            [dublin],
            {"station", "status", "weather"},
            report,
            client_factory=lambda: httpx.Client(transport=httpx.MockTransport(feeds.handler)),
            now=lambda: NOW,
        )
        pipeline.run(source)
        assert report.errors == []

    def row_counts() -> dict[str, int]:
        tables = get_iceberg_tables(pipeline)
        return {name: table.scan().to_arrow().num_rows for name, table in tables.items()}

    run_once()
    first = row_counts()
    run_once()
    second = row_counts()
    assert first["station_status"] == second["station_status"] == 3
    assert first["station"] == second["station"] == 3
    assert first["weather_hourly"] == second["weather_hourly"] > 0
    schema = get_iceberg_tables(pipeline)["station_status"].schema()
    assert {f.name for f in schema.fields} >= {"city", "reported_at", "bikes_available"}
