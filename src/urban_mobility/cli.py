"""Command line entry point: `lakehouse <command>`.

Commands: validate-config, bootstrap, ingest, transform. Orchestration is deliberately this small:
the compose `schedule` profile runs `ingest --loop` and the Makefile chains the rest.
"""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import time
from pathlib import Path

from urban_mobility.cities import load_cities
from urban_mobility.settings import Settings

PARTS_DEFAULT = ("station", "status", "history", "weather")


def _csv(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lakehouse", description=__doc__)
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("validate-config", help="Validate every cities/*.yaml and print a summary.")
    sub.add_parser(
        "bootstrap", help="Create the RustFS bucket and the Polaris catalog (idempotent)."
    )

    ingest = sub.add_parser("ingest", help="Run the dlt pipeline into Iceberg tables in Polaris.")
    ingest.add_argument("--cities", type=_csv, default=None, help="comma separated city ids")
    ingest.add_argument(
        "--parts",
        type=_csv,
        default=list(PARTS_DEFAULT),
        help=f"subset of {','.join(PARTS_DEFAULT)}",
    )
    ingest.add_argument(
        "--loop-seconds",
        type=int,
        default=0,
        help="repeat forever with this pause between runs (0 = run once)",
    )

    transform = sub.add_parser("transform", help="Run `dbt deps` and `dbt build`.")
    transform.add_argument("--select", default=None, help="dbt node selection")
    transform.add_argument("--project-dir", default="dbt")
    return parser


def cmd_validate(settings: Settings) -> int:
    cities = load_cities(settings.cities_dir, max_wave=2)
    for c in cities:
        print(
            f"{c.city}: wave {c.wave}, {len(c.bike_share)} bike feed(s), "
            f"{len(c.weather)} weather source(s), tz {c.timezone}"
        )
    return 0


def cmd_bootstrap(settings: Settings) -> int:
    from urban_mobility.bootstrap import run_bootstrap

    print(run_bootstrap(settings))
    return 0


def cmd_ingest(
    settings: Settings, cities_arg: list[str] | None, parts: list[str], loop: int
) -> int:
    from urban_mobility.pipeline import PARTS, run_ingest

    unknown = sorted(set(parts) - set(PARTS))
    if unknown:
        print(f"unknown parts: {unknown}; choose from {list(PARTS)}", file=sys.stderr)
        return 2
    cities = load_cities(settings.cities_dir, only=cities_arg)
    status = 0
    while True:
        report = run_ingest(settings, cities, set(parts))
        for error in report.errors:
            print(f"ERROR {error}", file=sys.stderr)
        status = 1 if report.errors else 0
        if loop <= 0:
            return status
        time.sleep(loop)


def cmd_transform(select: str | None, project_dir: str) -> int:
    project = Path(project_dir)
    base = ["dbt"]
    common = ["--project-dir", str(project), "--profiles-dir", str(project)]
    subprocess.run([*base, "deps", *common], check=True)
    build = [*base, "build", *common]
    if select:
        build += ["--select", select]
    return subprocess.run(build, check=False).returncode


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = Settings.from_env()
    if args.command == "validate-config":
        return cmd_validate(settings)
    if args.command == "bootstrap":
        return cmd_bootstrap(settings)
    if args.command == "ingest":
        return cmd_ingest(settings, args.cities, args.parts, args.loop_seconds)
    if args.command == "transform":
        return cmd_transform(args.select, args.project_dir)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
