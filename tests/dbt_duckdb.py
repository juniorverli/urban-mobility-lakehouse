"""Runs the dbt models on DuckDB so their logic can be tested without Trino.

Not dbt: a small harness that renders each model with Jinja, translates the Trino SQL to DuckDB with
sqlglot, and materialises models in dependency order. The `to_utc` / `to_local` macros are swapped
for DuckDB equivalents with the same meaning. Anything that only exists in Trino (table
materialisation options, the Iceberg catalog, vended credentials) is out of reach, so this proves
the SQL logic and not the stack.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

import duckdb
import jinja2
import sqlglot
import yaml

DBT = Path(__file__).resolve().parent.parent / "dbt"

DUCKDB_MACROS = """
{% macro to_utc(column) -%}cast({{ column }} as timestamp){%- endmacro %}
{% macro to_local(column_utc, timezone_column) -%}
timezone({{ timezone_column }}, timezone('UTC', {{ column_utc }}))
{%- endmacro %}
"""


def project_vars(**overrides: Any) -> dict[str, Any]:
    base = yaml.safe_load((DBT / "dbt_project.yml").read_text())["vars"]
    return {**base, **overrides}


def _macros() -> Any:
    env = jinja2.Environment()
    source = (DBT / "macros" / "utc.sql").read_text()
    season = source[source.index("{#- Meteorological season") :]
    return env.from_string(DUCKDB_MACROS + season).module


def _refs(sql: str) -> set[str]:
    return set(re.findall(r"ref\('([^']+)'\)", sql))


def _render(sql: str, vars_: dict[str, Any]) -> str:
    macros = _macros()
    rendered = (
        jinja2.Environment(undefined=jinja2.StrictUndefined)
        .from_string(sql)
        .render(
            ref=lambda name: name,
            source=lambda _src, table: f"bronze_{table}",
            var=lambda name: vars_[name],
            to_utc=macros.to_utc,
            to_local=macros.to_local,
            season=macros.season,
        )
    )
    return sqlglot.transpile(rendered, read="trino", write="duckdb")[0]


def model_order() -> list[Path]:
    """Model files so that every model comes after the models it refs (seeds are loaded first)."""
    files = {p.stem: p for p in sorted((DBT / "models").rglob("*.sql"))}
    deps = {name: _refs(p.read_text()) & set(files) for name, p in files.items()}
    ordered: list[str] = []
    while len(ordered) < len(files):
        ready = [n for n in sorted(files) if n not in ordered and deps[n] <= set(ordered)]
        if not ready:
            raise RuntimeError(f"cycle among models: {sorted(set(files) - set(ordered))}")
        ordered += ready
    return [files[n] for n in ordered]


def load_seed(con: duckdb.DuckDBPyConnection, name: str) -> None:
    with (DBT / "seeds" / f"{name}.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    columns = list(rows[0])
    types = {"wave": "integer"}
    ddl = ", ".join(f"{c} {types.get(c, 'varchar')}" for c in columns)
    con.execute(f"create table {name} ({ddl})")
    for row in rows:
        con.execute(
            f"insert into {name} values ({', '.join('?' for _ in columns)})",
            [int(v) if types.get(c) == "integer" else v for c, v in row.items()],
        )


def insert_models(con: duckdb.DuckDBPyConnection, table: str, rows: list[Any]) -> None:
    """Insert pydantic models as rows of an existing bronze table."""
    for row in rows:
        data = row.model_dump()
        columns = ", ".join(data)
        con.execute(
            f"insert into {table} ({columns}) values ({', '.join('?' for _ in data)})",
            list(data.values()),
        )


BRONZE_DDL = {
    "bronze_station": """create table bronze_station (city varchar, source varchar,
        station_id varchar, name varchar, lat double, lon double, capacity bigint,
        address varchar, observed_at timestamptz)""",
    "bronze_station_status": """create table bronze_station_status (city varchar, source varchar,
        station_id varchar, reported_at timestamptz, fetched_at timestamptz,
        bikes_available bigint, ebikes_available bigint, docks_available bigint,
        bikes_disabled bigint, is_installed boolean, is_renting boolean, is_returning boolean)""",
    "bronze_trip": """create table bronze_trip (city varchar, source varchar, trip_id varchar,
        started_at timestamptz, ended_at timestamptz, duration_s bigint,
        start_station_id varchar, end_station_id varchar, start_station_name varchar,
        end_station_name varchar, start_lat double, start_lon double, end_lat double,
        end_lon double, user_type varchar, bike_type varchar)""",
    "bronze_cycle_count_hourly": """create table bronze_cycle_count_hourly (city varchar,
        source varchar, counter_name varchar, site varchar, direction varchar,
        observed_at timestamptz, cyclists bigint)""",
    "bronze_weather_hourly": """create table bronze_weather_hourly (city varchar, source varchar,
        weather_station_id varchar, observed_at timestamptz, temperature_c double,
        precipitation_mm double, wind_speed_kmh double, wind_direction_deg double,
        snowfall_cm double, humidity_pct double, pressure_hpa double)""",
}


def new_warehouse() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("set TimeZone = 'UTC'")
    for ddl in BRONZE_DDL.values():
        con.execute(ddl)
    load_seed(con, "city")
    return con


def build(con: duckdb.DuckDBPyConnection, **var_overrides: Any) -> None:
    """Materialise every model as a table, in dependency order."""
    vars_ = project_vars(**var_overrides)
    for path in model_order():
        sql = _render(path.read_text(), vars_)
        con.execute(f"create or replace table {path.stem} as {sql}")


def singular_test_failures(con: duckdb.DuckDBPyConnection, **var_overrides: Any) -> dict[str, list]:
    """Run every dbt/tests/*.sql; a test passes when it returns no rows."""
    vars_ = project_vars(**var_overrides)
    failures = {}
    for path in sorted((DBT / "tests").glob("*.sql")):
        rows = con.execute(_render(path.read_text(), vars_)).fetchall()
        if rows:
            failures[path.stem] = rows
    return failures


def _generic_tests() -> list[tuple[str, str]]:
    """(label, SQL returning the failing rows) for every generic test declared in the yml files:
    not_null, unique, accepted_values, relationships, dbt_utils.accepted_range and
    dbt_utils.unique_combination_of_columns."""
    found: list[tuple[str, str]] = []

    def args_of(test: Any) -> tuple[str, dict[str, Any]]:
        if isinstance(test, str):
            return test, {}
        ((name, spec),) = test.items()
        return name, (spec or {}).get("arguments", spec or {})

    def ref_name(value: str) -> str:
        return re.search(r"ref\('([^']+)'\)", value).group(1)  # type: ignore[union-attr]

    def add(table: str, column: str | None, test: Any) -> None:
        name, args = args_of(test)
        name = name.split(".")[-1]
        label = f"{table}.{column or '*'}:{name}"
        if name == "not_null":
            found.append((label, f"select * from {table} where {column} is null"))
        elif name == "unique":
            found.append((label, f"select {column} from {table} group by 1 having count(*) > 1"))
        elif name == "accepted_values":
            values = ", ".join(repr(v) for v in args["values"])
            found.append(
                (
                    label,
                    f"select * from {table} where {column} is not null "
                    f"and {column} not in ({values})",
                )
            )
        elif name == "relationships":
            target, field = ref_name(args["to"]), args["field"]
            found.append(
                (
                    label,
                    f"select * from {table} where {column} is not null and {column} not in "
                    f"(select {field} from {target})",
                )
            )
        elif name == "accepted_range":
            checks = []
            if "min_value" in args:
                checks.append(f"{column} < {args['min_value']}")
            if "max_value" in args:
                checks.append(f"{column} > {args['max_value']}")
            found.append((label, f"select * from {table} where {' or '.join(checks)}"))
        elif name == "unique_combination_of_columns":
            cols = ", ".join(args["combination_of_columns"])
            found.append((label, f"select {cols} from {table} group by {cols} having count(*) > 1"))
        else:
            raise NotImplementedError(f"generic test {name} is not supported by the harness")

    for path in sorted(list((DBT / "models").rglob("*.yml")) + list((DBT / "seeds").glob("*.yml"))):
        content = yaml.safe_load(path.read_text())
        for source in content.get("sources", []):
            for table in source["tables"]:
                for column in table.get("columns", []):
                    for test in column.get("data_tests", []):
                        add(f"bronze_{table['name']}", column["name"], test)
        for kind in ("models", "seeds"):
            for node in content.get(kind, []):
                for test in node.get("data_tests", []):
                    add(node["name"], None, test)
                for column in node.get("columns", []):
                    for test in column.get("data_tests", []):
                        add(node["name"], column["name"], test)
    return found


def generic_test_failures(con: duckdb.DuckDBPyConnection) -> dict[str, list]:
    failures = {}
    for label, sql in _generic_tests():
        rows = con.execute(sql).fetchall()
        if rows:
            failures[label] = rows[:3]
    return failures


def generic_test_count() -> int:
    return len(_generic_tests())
