"""Trip parsers on synthetic files shaped like the real ones (no real trips are committed)."""

import zipfile
from collections import Counter
from datetime import UTC, datetime

import pytest

from urban_mobility.sources import trips


def _lines(fixtures, name):
    return (fixtures / name).read_text(encoding="utf-8-sig").splitlines()


def _parse(layout, fixtures, name, tz="UTC", city="x", source="s"):
    stats: Counter[str] = Counter()
    rows = list(trips.parse_trips(layout, _lines(fixtures, name), city, source, tz, stats))
    return rows, stats


def test_header_cleaning_unifies_layout_drift():
    assert trips.clean_header("Trip  Duration") == "trip_duration"
    assert trips.clean_header("Trip_Duration") == "trip_duration"
    assert trips.clean_header("﻿id_recorrido") == "id_recorrido"


def test_station_ids_lose_float_suffix_but_keep_leading_zeros():
    assert trips.identifier("7037.0") == "7037"
    assert trips.identifier(" 7037 ") == "7037"
    assert trips.identifier("0042") == "0042"
    assert trips.identifier("") is None
    assert trips.identifier("NULL") is None


# --- Toronto ---------------------------------------------------------------------------------


def test_toronto_2025_layout(fixtures):
    rows, stats = _parse("toronto", fixtures, "trips_toronto_2025_sample.csv", "America/Toronto")
    assert stats["rows"] == 4 and stats["skipped"] == 2  # no trip id; unreadable start time
    first = rows[0]
    assert first.trip_id == "900000001"
    # 08:05:10 Eastern daylight time is 12:05:10 UTC.
    assert first.started_at == datetime(2025, 3, 14, 12, 5, 10, tzinfo=UTC)
    assert first.ended_at == datetime(2025, 3, 14, 12, 15, 22, tzinfo=UTC)
    assert first.duration_s == 612
    assert first.end_station_id == "7002"  # float in the file
    assert first.user_type == "member" and first.bike_type == "iconic"
    assert rows[1].user_type == "casual" and rows[1].bike_type == "efit"


def test_toronto_trip_without_end_station_keeps_the_start(fixtures):
    rows, _ = _parse("toronto", fixtures, "trips_toronto_2025_sample.csv", "America/Toronto")
    open_ended = rows[2]
    assert open_ended.end_station_id is None and open_ended.end_station_name is None
    assert open_ended.start_station_id == "7003"


def test_toronto_local_time_follows_daylight_saving(fixtures):
    rows, _ = _parse("toronto", fixtures, "trips_toronto_2025_sample.csv", "America/Toronto")
    midnight_march_15 = rows[2]  # after the 9 March clock change: Eastern daylight time, UTC-4
    assert midnight_march_15.started_at == datetime(2025, 3, 15, 4, 2, 30, tzinfo=UTC)
    assert rows[0].started_at.utcoffset().total_seconds() == 0  # always stored as UTC
    # 2025-03-09 02:30 does not exist (clocks jump from 02:00 to 03:00); it must still parse.
    skipped_hour = rows[3]
    assert skipped_hour.started_at.date().isoformat() == "2025-03-09"


def test_toronto_2022_layout_has_other_headers_dates_and_user_types(fixtures):
    rows, stats = _parse("toronto", fixtures, "trips_toronto_2022_sample.csv", "America/Toronto")
    assert stats["rows"] == 2
    assert rows[0].started_at == datetime(2022, 1, 1, 5, 2, tzinfo=UTC)  # m/d/Y, local
    assert rows[0].duration_s == 540
    assert rows[0].user_type == "member"  # "Annual Member"
    assert rows[1].user_type == "casual"  # "Casual Member"
    assert rows[0].bike_type is None  # no Bike_Model column in 2022


# --- Oslo ------------------------------------------------------------------------------------


def test_oslo_times_are_utc_with_coordinates_and_no_user_type(fixtures):
    rows, stats = _parse("oslo", fixtures, "trips_oslo_sample.csv")
    assert stats["rows"] == 4
    first = rows[0]
    assert first.started_at == datetime(2025, 11, 30, 23, 6, 41, 343000, tzinfo=UTC)
    assert first.duration_s == 624
    assert (first.start_station_id, first.end_station_id) == ("501", "502")
    assert first.start_lat == pytest.approx(59.910001)
    assert first.end_station_name == "Demo gate"
    assert first.user_type is None


def test_oslo_trip_ids_are_unique_stable_and_count_identical_trips(fixtures):
    first, _ = _parse("oslo", fixtures, "trips_oslo_sample.csv")
    again, _ = _parse("oslo", fixtures, "trips_oslo_sample.csv")
    ids = [t.trip_id for t in first]
    assert len(set(ids)) == 4  # the two identical trips still get distinct ids
    assert ids == [t.trip_id for t in again]
    assert ids[2].split("-")[0] == ids[3].split("-")[0]
    assert (ids[2].split("-")[1], ids[3].split("-")[1]) == ("1", "2")


# --- Buenos Aires ----------------------------------------------------------------------------


def test_buenos_aires_spanish_headers_and_local_time(fixtures):
    rows, stats = _parse(
        "buenos_aires", fixtures, "trips_buenos_aires_sample.csv", "America/Argentina/Buenos_Aires"
    )
    assert stats["rows"] == 3
    first = rows[0]
    assert first.trip_id == "70000001"
    assert first.started_at == datetime(2024, 1, 23, 21, 36, tzinfo=UTC)  # UTC-3, no DST
    assert first.start_station_id == "513" and first.end_station_id == "498"
    assert first.start_station_name == "308 - EJEMPLO UNO"
    assert first.bike_type == "fit"
    assert first.duration_s == 568


def test_buenos_aires_zero_length_trip_and_missing_destination(fixtures):
    rows, _ = _parse(
        "buenos_aires", fixtures, "trips_buenos_aires_sample.csv", "America/Argentina/Buenos_Aires"
    )
    assert rows[1].duration_s == 0 and rows[1].ended_at == rows[1].started_at
    unfinished = rows[2]
    assert unfinished.end_station_id is None
    # The end time is missing in the file, so it is derived from start plus duration.
    assert unfinished.ended_at is not None
    assert (unfinished.ended_at - unfinished.started_at).total_seconds() == 1355


def test_buenos_aires_rider_columns_never_reach_the_model(fixtures):
    rows, _ = _parse(
        "buenos_aires", fixtures, "trips_buenos_aires_sample.csv", "America/Argentina/Buenos_Aires"
    )
    dumped = " ".join(str(t.model_dump()) for t in rows)
    for personal in ("111111", "222222", "333333", "MALE", "FEMALE"):
        assert personal not in dumped
    assert not {"user_id", "id_usuario", "gender", "genero"} & set(rows[0].model_dump())


# --- containers ------------------------------------------------------------------------------


def test_zip_members_are_read_one_csv_at_a_time(tmp_path, fixtures):
    archive = tmp_path / "bikeshare-ridership-2025.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.write(fixtures / "trips_toronto_2025_sample.csv", "bikeshare_2025_03.csv")
        z.write(fixtures / "trips_toronto_2022_sample.csv", "bikeshare_2025_04.csv")
        z.writestr("__MACOSX/._bikeshare_2025_03.csv", b"junk")
        z.writestr("readme.txt", b"not a csv")
    names = []
    total = 0
    for name, lines in trips.zip_csv_members(archive):
        names.append(name)
        total += sum(1 for _ in trips.parse_trips("toronto", lines, "t", "s", "America/Toronto"))
    assert names == ["bikeshare_2025_03.csv", "bikeshare_2025_04.csv"]
    assert total == 4 + 2


def test_buenos_aires_bom_survives_a_zip(tmp_path, fixtures):
    archive = tmp_path / "recorridos-realizados-2024.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.write(fixtures / "trips_buenos_aires_sample.csv", "recorridos_2024.csv")
    rows = []
    for _name, lines in trips.zip_csv_members(archive):  # consume each member before the next
        rows += trips.parse_trips("buenos_aires", lines, "b", "s", "America/Argentina/Buenos_Aires")
    assert len(rows) == 3 and rows[0].trip_id == "70000001"


def test_empty_input_yields_nothing():
    assert list(trips.parse_trips("oslo", [], "o", "s", "UTC")) == []
    assert list(trips.parse_trips("oslo", ["started_at,ended_at"], "o", "s", "UTC")) == []
