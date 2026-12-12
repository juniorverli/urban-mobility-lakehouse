from datetime import UTC, datetime

import pytest

from urban_mobility.sources import weather


def test_met_eireann_padded_strings_and_placeholders(load_json):
    rows = weather.parse_met_eireann(
        load_json("met_eireann_dublin_today_sample.json"), "dublin", "met", "dublin"
    )
    assert rows == sorted(rows, key=lambda r: r.observed_at)
    last = rows[-1]
    assert last.observed_at == datetime(2026, 12, 11, 18, 0, tzinfo=UTC)
    assert last.temperature_c == 6.0
    assert last.precipitation_mm == 0.0
    assert last.humidity_pct == 85.0
    assert last.pressure_hpa == 1021.0
    assert last.wind_direction_deg == 90.0
    assert last.snowfall_cm is None
    assert last.condition == "Cloudy"


def test_met_eireann_missing_markers_become_none():
    payload = [
        {
            "date": "12-12-2026",
            "reportTime": "09:00",
            "temperature": "8",
            "windSpeed": "NA",
            "rainfall": "-",
            "humidity": " 98 ",
            "pressure": "",
            "windDirection": 0,
        }
    ]
    row = weather.parse_met_eireann(payload, "dublin", "met", "dublin")[0]
    assert row.wind_speed_kmh is None
    assert row.precipitation_mm is None
    assert row.pressure_hpa is None
    assert row.humidity_pct == 98.0


def test_met_eireann_wind_unit_conversion_and_dedupe():
    row = {"date": "12-12-2026", "reportTime": "09:00", "windSpeed": "10"}
    rows = weather.parse_met_eireann([row, row], "dublin", "met", "dublin", wind_speed_unit="knots")
    assert len(rows) == 1
    assert rows[0].wind_speed_kmh == pytest.approx(18.52)


def test_met_eireann_local_timezone_conversion():
    row = {"date": "01-07-2026", "reportTime": "12:00", "temperature": "20"}
    out = weather.parse_met_eireann([row], "dublin", "met", "dublin", tz_name="Europe/Dublin")
    assert out[0].observed_at == datetime(2026, 7, 1, 11, 0, tzinfo=UTC)


def test_eccc_units_and_nulls(load_json):
    rows = weather.parse_eccc(load_json("eccc_climate_hourly_sample.json"), "toronto", "eccc")
    assert rows, "fixture should contain features"
    first = rows[0]
    assert first.weather_station_id == "6158731"
    assert first.observed_at == datetime(2026, 8, 18, 5, 0, tzinfo=UTC)
    assert first.temperature_c == 18.7
    assert first.wind_direction_deg == 340.0  # tens of degrees in the source
    assert first.pressure_hpa == pytest.approx(993.3)  # kPa in the source
    assert first.precipitation_mm is None  # null in the source, not zero
    assert first.snowfall_cm is None
    assert first.condition is None  # "NA" in the source


def test_open_meteo_columns_to_rows():
    payload = {
        "hourly": {
            "time": ["2026-11-01T00:00", "2026-11-01T01:00"],
            "temperature_2m": [9.1, None],
            "precipitation": [0.0, 1.2],
            "wind_speed_10m": [12.0, 14.5],
            "wind_direction_10m": [200, 210],
            "snowfall": [0.0, 0.0],
            "relative_humidity_2m": [88, 90],
            "surface_pressure": [1001.2, 1001.0],
        }
    }
    rows = weather.parse_open_meteo(payload, "dublin", "open_meteo", "53.4,-6.2")
    assert len(rows) == 2
    assert rows[0].observed_at == datetime(2026, 11, 1, 0, 0, tzinfo=UTC)
    assert rows[1].temperature_c is None
    assert rows[1].precipitation_mm == 1.2
    assert rows[1].snowfall_cm == 0.0


def test_open_meteo_params_request_utc_and_kmh():
    params = weather.open_meteo_params(53.4264, -6.2499, "2026-01-01", "2026-01-31")
    assert params["timezone"] == "UTC"
    assert params["wind_speed_unit"] == "kmh"
    assert "precipitation" in params["hourly"]
