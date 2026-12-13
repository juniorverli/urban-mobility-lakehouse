from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from urban_mobility import models


@pytest.mark.parametrize(
    ("model", "columns", "key"),
    [
        (models.Station, models.STATION_COLUMNS, models.STATION_KEY),
        (models.StationStatus, models.STATION_STATUS_COLUMNS, models.STATION_STATUS_KEY),
        (models.WeatherHourly, models.WEATHER_HOURLY_COLUMNS, models.WEATHER_HOURLY_KEY),
        (models.Trip, models.TRIP_COLUMNS, ("city", "source", "trip_id", "started_at")),
        (
            models.CycleCount,
            models.CYCLE_COUNT_COLUMNS,
            ("city", "source", "counter_name", "observed_at"),
        ),
    ],
)
def test_column_hints_cover_every_field_and_keys_exist(model, columns, key):
    assert set(columns) == set(model.model_fields)
    assert set(key) <= set(model.model_fields)
    for name in key:
        assert columns[name].get("nullable") is False


def test_naive_timestamps_are_rejected():
    with pytest.raises(ValidationError):
        models.StationStatus(city="x", source="s", station_id="1", reported_at=datetime(2026, 1, 1))
    with pytest.raises(ValidationError):
        models.Trip(city="x", source="s", trip_id="1", started_at=datetime(2026, 1, 1))


def test_timestamps_are_normalised_to_utc():
    from datetime import timedelta

    plus_one = timezone(timedelta(hours=1))
    row = models.StationStatus(
        city="x", source="s", station_id="1", reported_at=datetime(2026, 1, 1, 1, tzinfo=plus_one)
    )
    assert row.reported_at.utcoffset() == timedelta(0)
    assert row.reported_at.hour == 0
