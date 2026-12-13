from datetime import UTC, datetime

from urban_mobility.sources import weather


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


def test_open_meteo_params_request_era5_utc_and_kmh():
    params = weather.open_meteo_params(53.35, -6.26, "2024-01-01", "2024-01-31")
    assert params["models"] == "era5"  # one reanalysis model for every city, never best_match
    assert params["timezone"] == "UTC"
    assert params["wind_speed_unit"] == "kmh"
    assert "precipitation" in params["hourly"]
