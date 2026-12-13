"""The dbt models, run on DuckDB over the fixtures (see tests/dbt_duckdb.py).

Bronze is filled by the real parsers, so a change to a parser, a model or a dbt test that breaks the
contract between them fails here. Fixtures are tiny, so the coverage thresholds are lowered.
"""

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from dbt_duckdb import (
    build,
    generic_test_count,
    generic_test_failures,
    insert_models,
    new_warehouse,
    singular_test_failures,
)
from urban_mobility.models import Station
from urban_mobility.sources import counters, trips, weather

VARS = {
    "min_trips_per_covered_day": 1,
    "min_snapshots_per_covered_day": 1,
    "min_weather_hours_per_covered_day": 20,
}
FIXTURES = Path(__file__).resolve().parent / "fixtures"
SEEN = datetime(2026, 12, 1, tzinfo=UTC)


def _lines(name: str) -> list[str]:
    return (FIXTURES / name).read_text(encoding="utf-8-sig").splitlines()


def _era5(city: str, days: list[date], temperature: float = 5.0, rain=lambda d, h: 0.0):
    """Weather rows for whole days through the real Open-Meteo parser."""
    times = [f"{d.isoformat()}T{h:02d}:00" for d in days for h in range(24)]
    payload = {
        "hourly": {
            "time": times,
            "temperature_2m": [temperature] * len(times),
            "precipitation": [rain(t[:10], int(t[11:13])) for t in times],
            "wind_speed_10m": [10.0] * len(times),
            "wind_direction_10m": [180] * len(times),
            "snowfall": [0.0] * len(times),
            "relative_humidity_2m": [80] * len(times),
            "surface_pressure": [1000.0] * len(times),
        }
    }
    return weather.parse_open_meteo(payload, city, "open_meteo_era5", "grid")


def _station(city: str, station_id: str, name: str, capacity: int = 20) -> Station:
    return Station(
        city=city,
        source="gbfs",
        station_id=station_id,
        name=name,
        lat=1.0,
        lon=2.0,
        capacity=capacity,
        observed_at=SEEN,
    )


@pytest.fixture(scope="module")
def warehouse():
    con = new_warehouse()
    # Oslo: 4 trips on 30 Nov and 1 Dec 2025 (two identical), stations 501 and 502 in the feed.
    oslo = list(trips.parse_trips("oslo", _lines("trips_oslo_sample.csv"), "oslo", "o", "UTC"))
    toronto = list(
        trips.parse_trips(
            "toronto", _lines("trips_toronto_2025_sample.csv"), "toronto", "t", "America/Toronto"
        )
    )
    ba = list(
        trips.parse_trips(
            "buenos_aires",
            _lines("trips_buenos_aires_sample.csv"),
            "buenos_aires",
            "b",
            "America/Argentina/Buenos_Aires",
        )
    )
    insert_models(con, "bronze_trip", oslo + toronto + ba)
    # A re-loaded period: the same Oslo trips again (exact duplicates), as after a failed run.
    insert_models(con, "bronze_trip", oslo)
    insert_models(
        con,
        "bronze_station",
        [
            _station("oslo", "501", "Example plass"),
            _station("oslo", "502", "Demo gate"),
            _station("toronto", "7001", "Example St"),
            _station("toronto", "7002", "Sample Park"),
            _station("toronto", "7003", "Demo Plaza"),
            _station("buenos_aires", "513", "308 - EJEMPLO UNO"),
            _station("buenos_aires", "498", "055 - DEMO"),
            _station("buenos_aires", "467", "328 - PRUEBA DOS"),
            _station("buenos_aires", "460", "133 - MUESTRA"),
        ],
    )
    cycle = list(
        counters.parse_cycle_counts(
            _lines("cycle_counts_dcc_sample.csv"), "dublin", "dcc", "Europe/Dublin"
        )
    )
    insert_models(con, "bronze_cycle_count_hourly", cycle)
    insert_models(con, "bronze_cycle_count_hourly", cycle)  # re-loaded file
    days = {
        "oslo": [date(2025, 11, 30), date(2025, 12, 1)],
        "toronto": [date(2025, 3, 14), date(2025, 3, 15)],
        "buenos_aires": [date(2024, 1, 23), date(2024, 1, 24)],
    }
    for city, city_days in days.items():
        rain = (lambda d, h: 3.0 if h == 8 else 0.0) if city == "oslo" else (lambda d, h: 0.0)
        insert_models(con, "bronze_weather_hourly", _era5(city, city_days, rain=rain))
    build(con, **VARS)
    return con


def q(con, sql, *params):
    return con.execute(sql, list(params)).fetchall()


def test_every_model_builds_on_duckdb(warehouse):
    for table in (
        "stg_trip",
        "int_trip_hourly",
        "fct_station_activity_hourly",
        "mart_usage_vs_weather",
    ):
        assert q(warehouse, f"select count(*) from {table}")[0][0] > 0, table


def test_reloaded_trips_are_deduplicated_in_staging(warehouse):
    assert q(warehouse, "select count(*) from bronze_trip where city = 'oslo'")[0][0] == 8
    assert q(warehouse, "select count(*) from stg_trip where city = 'oslo'")[0][0] == 4
    assert (
        q(warehouse, "select count(*) from stg_cycle_count")[0][0]
        == q(
            warehouse,
            "select count(*) from (select distinct counter_name, hour_utc from stg_cycle_count)",
        )[0][0]
    )


def test_singular_dbt_tests_pass_on_good_data(warehouse):
    failures = singular_test_failures(warehouse, **VARS)
    # Oslo station 503 is not in the feed, so only that test may fire (see the next test).
    assert set(failures) <= {"assert_trip_stations_exist_in_live_feed"}, failures


def test_every_generic_dbt_test_in_the_yml_files_passes_on_the_fixtures(warehouse):
    assert generic_test_count() >= 90  # the harness really read the project's tests
    assert generic_test_failures(warehouse) == {}


def test_station_id_mismatch_with_the_live_feed_is_caught(warehouse):
    failures = singular_test_failures(warehouse, **VARS)
    rows = failures["assert_trip_stations_exist_in_live_feed"]
    assert [r[0] for r in rows] == ["oslo"]  # 1 of 3 Oslo stations is missing from the feed


def test_trip_hourly_counts_starts_and_ends_in_their_own_hours(warehouse):
    rows = q(
        warehouse,
        """select station_id, hour_utc, trips_started, trips_ended, minutes_ridden
           from int_trip_hourly where city = 'oslo' order by hour_utc, station_id""",
    )
    # The two identical 07:30 trips from 501 count twice; both end at 503 at 07:40 UTC.
    by_key = {(r[0], r[1].hour, r[1].day): r for r in rows}
    assert by_key[("501", 7, 1)][2] == 2
    assert by_key[("503", 7, 1)][3] == 2
    assert by_key[("501", 7, 1)][4] == pytest.approx(20.0)  # two 10 minute trips


def test_fact_is_reconciled_with_raw_trips_and_zero_filled(warehouse):
    total = q(
        warehouse, "select sum(trips_started) from fct_station_activity_hourly where city='oslo'"
    )
    assert total[0][0] == 4
    # Zero filled: an hour with no trips at a known station exists in the fact table.
    quiet = q(
        warehouse,
        """select count(*) from fct_station_activity_hourly
           where city = 'oslo' and station_id = '501' and trips_started = 0""",
    )
    assert quiet[0][0] > 0
    keys = q(
        warehouse,
        "select count(*), count(distinct (station_key, hour_utc)) from fct_station_activity_hourly",
    )
    assert keys[0][0] == keys[0][1]


def test_measurement_is_carried_from_the_city(warehouse):
    assert dict(
        q(
            warehouse,
            "select city, any_value(measurement) from fct_station_activity_hourly group by 1",
        )
    ) == {
        "oslo": "trips",
        "toronto": "trips",
        "buenos_aires": "trips",
    }


def test_season_is_hemisphere_aware_and_follows_local_time(warehouse):
    def seasons(city):
        return dict(
            q(
                warehouse,
                f"select season, count(*) from fct_weather_hourly where city = '{city}' group by 1",
            )
        )

    # 30 Nov and 1 Dec UTC in Oslo: the hour after 23:00 UTC is already 1 December local time.
    assert seasons("oslo") == {"autumn": 23, "winter": 25}
    # Buenos Aires in January is summer; the same month in the north would be winter.
    assert seasons("buenos_aires") == {"summer": 48}
    assert seasons("toronto") == {"spring": 48}  # March in the north


def test_local_hour_uses_the_city_timezone_and_daylight_saving(warehouse):
    # 08:00 UTC in Oslo in December (UTC+1) is 09:00 local; in Buenos Aires (UTC-3) it is 05:00.
    oslo = q(
        warehouse,
        "select local_hour from fct_weather_hourly where city='oslo' and hour_utc = timestamp '2025-12-01 08:00:00'",
    )
    ba = q(
        warehouse,
        "select local_hour from fct_weather_hourly where city='buenos_aires' and hour_utc = timestamp '2024-01-23 08:00:00'",
    )
    toronto = q(
        warehouse,
        "select local_hour from fct_weather_hourly where city='toronto' and hour_utc = timestamp '2025-03-14 12:00:00'",
    )
    assert oslo == [(9,)] and ba == [(5,)]
    assert toronto == [(8,)]  # daylight time, UTC-4, since 9 March


def test_precipitation_bands_use_the_dry_threshold(warehouse):
    bands = dict(
        q(
            warehouse,
            """select hour_utc, precipitation_category from fct_weather_hourly
               where city = 'oslo' and hour_utc in (timestamp '2025-12-01 08:00:00', timestamp '2025-12-01 09:00:00')""",
        )
    )
    assert bands[datetime(2025, 12, 1, 8)] == "moderate"
    assert bands[datetime(2025, 12, 1, 9)] == "none"


def test_mart_joins_usage_to_weather_and_keeps_the_measurement(warehouse):
    rows = q(
        warehouse,
        """select city, measurement, sum(trips_started), bool_and(has_weather)
           from mart_usage_vs_weather group by 1, 2 order by 1""",
    )
    # Toronto: 4 trips in the file, but the one on 9 March is on a day with no weather, so it is
    # outside the covered days.
    assert rows == [
        ("buenos_aires", "trips", 3, True),
        ("oslo", "trips", 4, True),
        ("toronto", "trips", 3, True),
    ]


def test_usage_index_is_relative_to_dry_hours_of_the_same_month(warehouse):
    rows = q(
        warehouse,
        "select usage_index, dry_baseline_per_station from mart_usage_vs_weather where usage_index is not null",
    )
    assert rows, "at least one hour has a dry baseline"
    assert all(index >= 0 for index, _ in rows)


def test_cycle_counter_totals_only_and_proxy_mart(warehouse):
    sites = {r[0] for r in q(warehouse, "select distinct site from fct_cycle_count_hourly")}
    assert sites == {
        "Charleville Mall",
        "Griffith Avenue (Lane Side)",
        "Richmond Street Outbound",
        "Grove Road Totem",
    }
    first = q(
        warehouse,
        "select sum(cyclists), count(*) from fct_cycle_count_hourly where hour_utc = timestamp '2025-01-01 00:00:00'",
    )
    assert first == [(12, 3)]  # 3 + 4 + 5 from the site totals, not the direction columns
