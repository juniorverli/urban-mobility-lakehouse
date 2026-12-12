"""Smart Dublin historical station status: one CSV per month, 5-minute cadence, CC BY.

Columns (probed): system_id, last_reported, station_id, num_bikes_available, num_docks_available,
is_installed, is_renting, is_returning, name, short_name, address, lat, lon, region_id, capacity.
`last_reported` is a naive `YYYY-MM-DD HH:MM:SS` string; its timezone is a config value.
Rows are not sorted by time or station within a file, so callers must not assume order.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from urban_mobility.models import StationStatus
from urban_mobility.sources.gbfs import _to_bool, _to_int

_MONTH_IN_NAME = re.compile(r"station_status_(\d{2})(\d{4})\.csv", re.IGNORECASE)
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"


def month_of_resource_url(url: str) -> str | None:
    """`.../dublin-bikes_station_status_062026.csv` -> `2026-06`."""
    match = _MONTH_IN_NAME.search(url)
    if not match:
        return None
    month, year = match.groups()
    return f"{year}-{month}"


def list_month_resources(package: dict[str, Any]) -> dict[str, str]:
    """From a CKAN `package_show` response, return {YYYY-MM: csv url}, sorted by month."""
    resources = (package.get("result") or package).get("resources", [])
    found: dict[str, str] = {}
    for resource in resources:
        url = resource.get("url", "")
        if str(resource.get("format", "")).lower() != "csv":
            continue
        month = month_of_resource_url(url)
        if month:
            found[month] = url
    return dict(sorted(found.items()))


def parse_timestamp(value: str, tz_name: str) -> datetime | None:
    try:
        naive = datetime.strptime(value.strip(), TIMESTAMP_FORMAT)
    except (ValueError, AttributeError):
        return None
    return naive.replace(tzinfo=ZoneInfo(tz_name)).astimezone(UTC)


def parse_history_rows(
    lines: Iterable[str], city: str, source: str, tz_name: str
) -> Iterator[StationStatus]:
    """Stream normalised snapshots from CSV text lines. Bad rows are skipped, not fatal."""
    reader = csv.DictReader(lines)
    for row in reader:
        reported_at = parse_timestamp(row.get("last_reported", ""), tz_name)
        station_id = (row.get("station_id") or "").strip()
        if reported_at is None or not station_id:
            continue
        yield StationStatus(
            city=city,
            source=source,
            station_id=station_id,
            reported_at=reported_at,
            fetched_at=None,
            bikes_available=_to_int(row.get("num_bikes_available")),
            ebikes_available=None,
            docks_available=_to_int(row.get("num_docks_available")),
            bikes_disabled=None,
            is_installed=_to_bool(row.get("is_installed")),
            is_renting=_to_bool(row.get("is_renting")),
            is_returning=_to_bool(row.get("is_returning")),
        )
