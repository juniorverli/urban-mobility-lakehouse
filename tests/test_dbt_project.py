"""Offline checks of the dbt project: SQL syntax (Trino dialect via sqlglot), seed consistency with
the city configs, and `dbt parse` when dbt is installed. None of this needs a running warehouse."""

import csv
import re
import shutil
import subprocess
from pathlib import Path

import jinja2
import pytest
import sqlglot
import yaml

from urban_mobility.cities import load_cities

ROOT = Path(__file__).resolve().parent.parent
DBT = ROOT / "dbt"
VARS = yaml.safe_load((DBT / "dbt_project.yml").read_text())["vars"]


def _render(path: Path) -> str:
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    macros = env.from_string((DBT / "macros" / "utc.sql").read_text()).module

    def ref(name: str) -> str:
        return f"analytics.{name}"

    def source(src: str, table: str) -> str:
        return f"{src}.{table}"

    template = env.from_string(path.read_text())
    return template.render(
        ref=ref,
        source=source,
        var=lambda name: VARS[name],
        to_utc=macros.to_utc,
        to_local=macros.to_local,
        season=macros.season,
    )


MODEL_FILES = sorted((DBT / "models").rglob("*.sql")) + sorted((DBT / "tests").glob("*.sql"))


@pytest.mark.parametrize("path", MODEL_FILES, ids=lambda p: p.name)
def test_model_sql_parses_as_trino(path):
    sql = _render(path)
    sqlglot.parse_one(sql, read="trino")  # raises ParseError on invalid syntax


def test_every_model_is_documented():
    documented = {}
    for yml in (DBT / "models").rglob("*.yml"):
        content = yaml.safe_load(yml.read_text())
        for model in content.get("models", []):
            documented[model["name"]] = model
    names = {p.stem for p in (DBT / "models").rglob("*.sql")}
    assert names == set(documented), "every model needs an entry in a schema yml"
    for model in documented.values():
        assert model.get("description"), model["name"]


def test_models_only_reference_known_models_and_sources():
    names = {p.stem for p in (DBT / "models").rglob("*.sql")} | {"city"}
    for path in MODEL_FILES:
        for ref in re.findall(r"ref\('([^']+)'\)", path.read_text()):
            assert ref in names, f"{path.name} refs unknown model {ref}"


def test_city_seed_matches_city_yaml(cities_dir):
    with (DBT / "seeds" / "city.csv").open() as handle:
        seed = {row["city"]: row for row in csv.DictReader(handle)}
    configs = {c.city: c for c in load_cities(cities_dir, max_wave=2)}
    assert set(seed) == set(configs)
    for city, config in configs.items():
        assert seed[city]["timezone"] == config.timezone
        assert seed[city]["country"] == config.country
        assert seed[city]["hemisphere"] == config.hemisphere
        assert seed[city]["measurement"] == config.measurement
        assert int(seed[city]["wave"]) == config.wave
        assert seed[city]["city_name"] == config.name


def test_retired_weather_priority_machinery_is_gone():
    assert not (DBT / "seeds" / "weather_source_priority.csv").exists()
    assert not (DBT / "models" / "intermediate" / "int_weather_hourly.sql").exists()


def test_every_bronze_table_the_pipeline_writes_is_a_declared_source():
    sources = yaml.safe_load((DBT / "models" / "staging" / "_sources.yml").read_text())
    declared = {t["name"] for t in sources["sources"][0]["tables"]}
    assert declared == {"station", "station_status", "trip", "cycle_count_hourly", "weather_hourly"}


def test_the_vars_the_models_use_are_defined():
    used = set()
    for path in MODEL_FILES:
        used |= set(re.findall(r"var\('([^']+)'\)", path.read_text()))
    assert used <= set(VARS), used - set(VARS)


@pytest.mark.skipif(shutil.which("dbt") is None, reason="dbt not installed")
def test_dbt_parse_runs_without_a_connection(tmp_path):
    packages = DBT / "dbt_packages"
    if not packages.exists():
        pytest.skip("run `dbt deps` first (needs network)")
    result = subprocess.run(
        [
            "dbt",
            "parse",
            "--project-dir",
            str(DBT),
            "--profiles-dir",
            str(DBT),
            "--target-path",
            str(tmp_path / "target"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
