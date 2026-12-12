import copy
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from urban_mobility.cities import CityConfig, load_cities, load_city


def test_repo_city_files_are_valid(cities_dir):
    cities = load_cities(cities_dir, max_wave=2)
    assert {c.city for c in cities} == {"dublin", "toronto", "montreal"}
    for city in cities:
        assert city.gbfs_feeds, f"{city.city} needs a live GBFS feed"
        assert city.weather, f"{city.city} needs a weather source"


def test_default_load_excludes_second_wave(cities_dir):
    assert {c.city for c in load_cities(cities_dir)} == {"dublin", "toronto"}


def test_naming_a_city_overrides_wave(cities_dir):
    assert [c.city for c in load_cities(cities_dir, only=["montreal"])] == ["montreal"]


def test_unknown_city_is_rejected(cities_dir):
    with pytest.raises(ValueError, match="unknown cities"):
        load_cities(cities_dir, only=["atlantis"])


def _dublin() -> dict:
    return yaml.safe_load(Path("cities/dublin.yaml").read_text())


def test_bad_timezone_rejected():
    data = _dublin()
    data["timezone"] = "Mars/Olympus"
    with pytest.raises(ValidationError, match="unknown timezone"):
        CityConfig.model_validate(data)


def test_http_url_rejected():
    data = _dublin()
    data["bike_share"][0]["discovery_url"] = "http://example.com/gbfs.json"
    with pytest.raises(ValidationError, match="https"):
        CityConfig.model_validate(data)


def test_duplicate_source_names_rejected():
    data = _dublin()
    data["weather"][1]["source"] = data["weather"][0]["source"]
    with pytest.raises(ValidationError, match="duplicate source"):
        CityConfig.model_validate(data)


def test_unknown_field_rejected():
    data = copy.deepcopy(_dublin())
    data["surprise"] = True
    with pytest.raises(ValidationError):
        CityConfig.model_validate(data)


def test_city_id_must_match_filename(tmp_path):
    data = _dublin()
    path = tmp_path / "cork.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError, match="file is named"):
        load_city(path)


def test_eccc_climate_identifier_shape():
    data = yaml.safe_load(Path("cities/toronto.yaml").read_text())
    data["weather"][0]["climate_identifier"] = "ABC"
    with pytest.raises(ValidationError):
        CityConfig.model_validate(data)
