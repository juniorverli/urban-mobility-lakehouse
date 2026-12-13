import copy
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from urban_mobility.cities import CityConfig, TripFiles, load_cities, load_city

CITIES = {"toronto", "oslo", "dublin", "buenos_aires"}


def test_repo_city_files_are_valid(cities_dir):
    cities = load_cities(cities_dir, max_wave=2)
    assert {c.city for c in cities} == CITIES
    for city in cities:
        assert city.gbfs_feeds, f"{city.city} needs a GBFS feed for station metadata"
        assert len(city.weather) == 1


def test_every_city_uses_the_same_weather_model_and_window(cities_dir):
    weather = [c.weather[0] for c in load_cities(cities_dir)]
    assert {w.type for w in weather} == {"open_meteo"}
    assert {w.model for w in weather} == {"era5"}
    assert {(w.start_date.isoformat(), w.end_date.isoformat()) for w in weather} == {
        ("2024-01-01", "2025-12-31")
    }


def test_usage_measurement_per_city(cities_dir):
    measured = {c.city: c.measurement for c in load_cities(cities_dir)}
    assert measured == {
        "toronto": "trips",
        "oslo": "trips",
        "buenos_aires": "trips",
        "dublin": "estimated_from_availability",
    }
    # Only the estimated city polls availability and carries cycle counters.
    for city in load_cities(cities_dir):
        polls = [f for f in city.gbfs_feeds if f.poll_status]
        assert bool(polls) == (city.city == "dublin")
        assert bool(city.counters) == (city.city == "dublin")


def test_hemispheres(cities_dir):
    assert {c.city: c.hemisphere for c in load_cities(cities_dir)} == {
        "toronto": "north",
        "oslo": "north",
        "dublin": "north",
        "buenos_aires": "south",
    }


def test_every_trip_and_data_source_states_its_attribution(cities_dir):
    for city in load_cities(cities_dir):
        for feed in city.trip_feeds + city.history_feeds + city.counters + city.weather:
            assert feed.attribution.strip(), f"{city.city}/{feed.source} has no attribution"
            assert feed.license.strip()


def test_trip_files_stay_inside_the_common_window(cities_dir):
    for city in load_cities(cities_dir):
        for feed in city.trip_feeds:
            assert feed.start_month == "2024-01" and feed.end_month == "2025-12"
        for feed in city.history_feeds:
            assert feed.start_month == "2024-01" and feed.end_month == "2025-12"


def test_naming_a_city_works_and_unknown_city_is_rejected(cities_dir):
    assert [c.city for c in load_cities(cities_dir, only=["oslo"])] == ["oslo"]
    with pytest.raises(ValueError, match="unknown cities"):
        load_cities(cities_dir, only=["atlantis"])


def test_montreal_and_other_unlicensed_systems_are_not_configured(cities_dir):
    assert not (cities_dir / "montreal.yaml").exists()


def _city(name: str = "dublin") -> dict:
    return yaml.safe_load(Path(f"cities/{name}.yaml").read_text())


def test_bad_timezone_rejected():
    data = _city()
    data["timezone"] = "Mars/Olympus"
    with pytest.raises(ValidationError, match="unknown timezone"):
        CityConfig.model_validate(data)


def test_http_url_rejected():
    data = _city()
    data["bike_share"][0]["discovery_url"] = "http://example.com/gbfs.json"
    with pytest.raises(ValidationError, match="https"):
        CityConfig.model_validate(data)


def test_duplicate_source_names_rejected():
    data = _city()
    data["counters"][0]["source"] = data["bike_share"][0]["source"]
    with pytest.raises(ValidationError, match="duplicate source"):
        CityConfig.model_validate(data)


def test_unknown_field_rejected():
    data = copy.deepcopy(_city())
    data["surprise"] = True
    with pytest.raises(ValidationError):
        CityConfig.model_validate(data)


def test_hemisphere_must_agree_with_the_weather_latitude():
    data = _city("buenos_aires")
    data["hemisphere"] = "north"
    with pytest.raises(ValidationError, match="contradicts latitude"):
        CityConfig.model_validate(data)


def test_exactly_one_weather_source():
    data = _city("oslo")
    data["weather"].append({**data["weather"][0], "source": "second"})
    with pytest.raises(ValidationError):
        CityConfig.model_validate(data)


def test_only_era5_is_accepted_as_weather_model():
    data = _city("oslo")
    data["weather"][0]["model"] = "best_match"
    with pytest.raises(ValidationError):
        CityConfig.model_validate(data)


def test_retired_weather_source_types_are_gone():
    data = _city("oslo")
    data["weather"][0]["type"] = "eccc"
    with pytest.raises(ValidationError):
        CityConfig.model_validate(data)


def test_city_id_must_match_filename(tmp_path):
    path = tmp_path / "cork.yaml"
    path.write_text(yaml.safe_dump(_city()))
    with pytest.raises(ValueError, match="file is named"):
        load_city(path)


def _trip_feed(**overrides) -> dict:
    base = _city("oslo")["bike_share"][1]
    return {**base, **overrides}


def test_monthly_trip_periods_span_the_window():
    periods = TripFiles.model_validate(_trip_feed()).periods()
    assert list(periods)[0] == "2024-01" and list(periods)[-1] == "2025-12"
    assert len(periods) == 24
    assert periods["2025-03"].endswith("/oslobysykkel.no/trips/v1/2025/03.csv")


def test_yearly_trip_periods_are_years():
    periods = TripFiles.model_validate(_city("toronto")["bike_share"][1]).periods()
    assert list(periods) == ["2024", "2025"]
    assert periods["2025"].endswith("bikeshare-ridership-2025.zip")


def test_trip_template_must_match_its_container():
    with pytest.raises(ValidationError, match="month"):
        TripFiles.model_validate(_trip_feed(url_template="https://x/{year}.csv"))
    with pytest.raises(ValidationError, match="year"):
        TripFiles.model_validate(_trip_feed(url_template="https://x/{month}.csv"))
    with pytest.raises(ValidationError, match="before start_month"):
        TripFiles.model_validate(_trip_feed(end_month="2023-12"))
    with pytest.raises(ValidationError, match="https"):
        TripFiles.model_validate(_trip_feed(url_template="http://x/{year}/{month}.csv"))


def test_unknown_trip_layout_rejected():
    with pytest.raises(ValidationError):
        TripFiles.model_validate(_trip_feed(layout="bixi"))
