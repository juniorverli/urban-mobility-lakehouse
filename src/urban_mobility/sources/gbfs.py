"""GBFS parsing for Dublin (2.3), Toronto (no version field) and BIXI (2.2).

The three feeds differ in small ways that are normalised here:
- booleans arrive as `true`/`false` (Dublin) or `1`/`0` (Toronto, BIXI);
- e-bikes are `num_ebikes_available` (BIXI), `num_bikes_available_types.ebike` (Toronto) or an
  entry in `vehicle_types_available` (Dublin);
- discovery documents are keyed by language (`data.en.feeds`) and Dublin only lists `fr`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from urban_mobility.models import Station, StationStatus


def _to_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
    return None


def _to_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def epoch_to_utc(value: Any) -> datetime | None:
    seconds = _to_int(value)
    if seconds is None or seconds <= 0:
        return None
    return datetime.fromtimestamp(seconds, tz=UTC)


def resolve_feed_urls(discovery: dict[str, Any], language: str = "en") -> dict[str, str]:
    """Return {feed name: url} from a gbfs.json document, preferring `language`."""
    data = discovery.get("data") or {}
    if "feeds" in data:
        feeds = data["feeds"]
    else:
        block = data.get(language) or next(iter(data.values()), None)
        if block is None:
            raise ValueError("GBFS discovery document has no language block")
        feeds = block.get("feeds", [])
    return {f["name"]: f["url"] for f in feeds if "name" in f and "url" in f}


def _ebikes(raw: dict[str, Any]) -> int | None:
    direct = _to_int(raw.get("num_ebikes_available"))
    if direct is not None:
        return direct
    types = raw.get("num_bikes_available_types")
    if isinstance(types, dict):
        value = _to_int(types.get("ebike", types.get("electric")))
        if value is not None:
            return value
    vehicle_types = raw.get("vehicle_types_available")
    if isinstance(vehicle_types, list):
        counts = [
            _to_int(v.get("count"))
            for v in vehicle_types
            if str(v.get("vehicle_type_id", "")).lower() in {"electrical", "electric", "ebike"}
        ]
        counts = [c for c in counts if c is not None]
        if counts:
            return sum(counts)
    return None


def parse_station_information(payload: dict[str, Any], city: str, source: str) -> list[Station]:
    observed_at = epoch_to_utc(payload.get("last_updated")) or datetime.now(UTC)
    stations = (payload.get("data") or {}).get("stations", [])
    out: list[Station] = []
    for raw in stations:
        station_id = raw.get("station_id")
        if station_id is None:
            continue
        out.append(
            Station(
                city=city,
                source=source,
                station_id=str(station_id),
                name=raw.get("name"),
                lat=_to_float(raw.get("lat")),
                lon=_to_float(raw.get("lon")),
                capacity=_to_int(raw.get("capacity")),
                address=raw.get("address"),
                observed_at=observed_at,
            )
        )
    return out


def parse_station_status(
    payload: dict[str, Any], city: str, source: str, fetched_at: datetime
) -> list[StationStatus]:
    """Normalise a station_status document. Stations without `last_reported` are skipped because
    a snapshot without a time cannot be placed in the series."""
    stations = (payload.get("data") or {}).get("stations", [])
    out: list[StationStatus] = []
    for raw in stations:
        station_id = raw.get("station_id")
        reported_at = epoch_to_utc(raw.get("last_reported"))
        if station_id is None or reported_at is None:
            continue
        out.append(
            StationStatus(
                city=city,
                source=source,
                station_id=str(station_id),
                reported_at=reported_at,
                fetched_at=fetched_at,
                bikes_available=_to_int(raw.get("num_bikes_available")),
                ebikes_available=_ebikes(raw),
                docks_available=_to_int(raw.get("num_docks_available")),
                bikes_disabled=_to_int(raw.get("num_bikes_disabled")),
                is_installed=_to_bool(raw.get("is_installed")),
                is_renting=_to_bool(raw.get("is_renting")),
                is_returning=_to_bool(raw.get("is_returning")),
            )
        )
    return out
