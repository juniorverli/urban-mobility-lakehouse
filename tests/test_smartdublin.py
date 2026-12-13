from datetime import UTC, datetime

from urban_mobility.sources import smartdublin


def test_month_from_resource_url():
    url = "https://data.smartdublin.ie/x/download/dublin-bikes_station_status_062026.csv"
    assert smartdublin.month_of_resource_url(url) == "2026-06"
    assert smartdublin.month_of_resource_url("https://x/other.csv") is None


def test_list_month_resources_sorted_and_csv_only():
    package = {
        "result": {
            "resources": [
                {"format": "CSV", "url": "https://x/dublin-bikes_station_status_052026.csv"},
                {"format": "CSV", "url": "https://x/dublin-bikes_station_status_042026.csv"},
                {"format": "JSON", "url": "https://x/dublin-bikes_station_status_072026.csv"},
                {"format": "CSV", "url": "https://x/readme.csv"},
            ]
        }
    }
    assert list(smartdublin.list_month_resources(package)) == ["2026-04", "2026-05"]


def test_parse_history_utc(fixtures):
    lines = (fixtures / "dublin_hist_station_status_sample.csv").read_text().splitlines()
    rows = list(smartdublin.parse_history_rows(lines, "dublin", "hist", "UTC"))
    assert len(rows) == 3
    assert rows[0].reported_at == datetime(2026, 6, 1, 0, 5, tzinfo=UTC)
    assert rows[0].bikes_available == 20
    assert rows[0].docks_available == 11
    assert rows[0].is_renting is True
    assert rows[0].fetched_at is None


def test_parse_history_local_time_shifts_to_utc(fixtures):
    lines = (fixtures / "dublin_hist_station_status_sample.csv").read_text().splitlines()
    rows = list(smartdublin.parse_history_rows(lines, "dublin", "hist", "Europe/Dublin"))
    # Dublin is on IST (UTC+1) on 1 June, so local 00:05 is 23:05 UTC the day before.
    assert rows[0].reported_at == datetime(2026, 5, 31, 23, 5, tzinfo=UTC)


def test_bad_rows_are_skipped():
    lines = [
        '"last_reported","station_id","num_bikes_available"',
        '"not a time","1",3',
        '"2026-06-01 00:05:00","",3',
        '"2026-06-01 00:05:00","7",3',
    ]
    rows = list(smartdublin.parse_history_rows(lines, "dublin", "h", "UTC"))
    assert [r.station_id for r in rows] == ["7"]
