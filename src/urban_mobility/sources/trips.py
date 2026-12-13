"""Trip file parsers: Bike Share Toronto, Oslo Bysykkel and Buenos Aires Ecobici.

Each city publishes a different CSV, so each layout has a small mapping function that turns a row
into the common `Trip`. Everything here is pure: rows in, trips out, no HTTP and no state.

Quirks handled, all seen in the real files:

* Toronto: times are local without an offset; the 2022 files write `Trip  Duration` with two
  spaces, `01/01/2022 00:02` dates and `Annual Member` user types and have no bike model; some
  years write station ids as floats (`7037.0`).
* Oslo: times are UTC with an offset and microseconds; there is no trip id, so one is built from
  the trip itself.
* Buenos Aires: a byte order mark, Spanish headers, local times, float user ids. `id_usuario` and
  `genero` describe the rider and are not read at all.
"""

from __future__ import annotations

import csv
import hashlib
import re
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, MutableMapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from urban_mobility.models import Trip

Row = dict[str, str]
Stats = MutableMapping[str, int]

LOCAL_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
)
_NULLS = {"", "null", "none", "na", "n/a", "nan", "\\n"}


def clean_header(name: str) -> str:
    """`Trip  Duration`, `Trip_Duration` and `﻿trip duration` all become `trip_duration`."""
    return re.sub(r"[^a-z0-9]+", "_", name.replace("﻿", "").strip().lower()).strip("_")


def read_rows(lines: Iterable[str]) -> Iterator[Row]:
    """Rows of a CSV as dicts keyed by cleaned header. Short rows are padded, not dropped."""
    reader = csv.reader(lines)
    try:
        header = [clean_header(h) for h in next(reader)]
    except StopIteration:
        return
    for values in reader:
        if not any(v.strip() for v in values):
            continue
        yield {
            name: (values[i].strip() if i < len(values) else "") for i, name in enumerate(header)
        }


def _text(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return None if text.lower() in _NULLS else text


def identifier(value: str | None) -> str | None:
    """`7037.0` -> `7037`, `0042` stays `0042`, empty and `NULL` -> None."""
    text = _text(value)
    if text is None:
        return None
    match = re.fullmatch(r"(\d+)\.0+", text)
    return match.group(1) if match else text


def _lower(value: str | None) -> str | None:
    text = _text(value)
    return text.lower() if text else None


def _int(value: str | None) -> int | None:
    text = _text(value)
    if text is None:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def _float(value: str | None) -> float | None:
    text = _text(value)
    if text is None:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def local_to_utc(value: str | None, zone: ZoneInfo) -> datetime | None:
    """Naive local wall-clock text to UTC. The repeated autumn hour resolves to its first pass."""
    text = _text(value)
    if text is None:
        return None
    for fmt in LOCAL_FORMATS:
        try:
            naive = datetime.strptime(text, fmt)
        except ValueError:
            continue
        return naive.replace(tzinfo=zone).astimezone(UTC)
    return None


def aware_to_utc(value: str | None) -> datetime | None:
    """ISO text with an offset (`2025-11-30 23:06:41.343000+00:00`) to UTC."""
    text = _text(value)
    if text is None:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else None


def user_type(value: str | None) -> str | None:
    text = (_text(value) or "").lower()
    if "casual" in text:
        return "casual"
    if "member" in text or "annual" in text:
        return "member"
    return None


def _ended(
    started: datetime, ended: datetime | None, duration: int | None
) -> tuple[datetime | None, int | None]:
    """Fill whichever of end time and duration the file left out."""
    if ended is None and duration is not None:
        ended = started + timedelta(seconds=duration)
    if duration is None and ended is not None:
        duration = int((ended - started).total_seconds())
    return ended, duration


Mapper = Callable[[Row], Trip | None]


def toronto_mapper(city: str, source: str, tz_name: str) -> Mapper:
    zone = ZoneInfo(tz_name)

    def map_row(row: Row) -> Trip | None:
        trip_id = identifier(row.get("trip_id"))
        started = local_to_utc(row.get("start_time"), zone)
        if trip_id is None or started is None:
            return None
        ended, duration = _ended(
            started, local_to_utc(row.get("end_time"), zone), _int(row.get("trip_duration"))
        )
        return Trip(
            city=city,
            source=source,
            trip_id=trip_id,
            started_at=started,
            ended_at=ended,
            duration_s=duration,
            start_station_id=identifier(row.get("start_station_id")),
            end_station_id=identifier(row.get("end_station_id")),
            start_station_name=_text(row.get("start_station_name")),
            end_station_name=_text(row.get("end_station_name")),
            user_type=user_type(row.get("user_type")),
            bike_type=_lower(row.get("bike_model")),
        )

    return map_row


def oslo_mapper(city: str, source: str, tz_name: str) -> Mapper:
    """Oslo has no trip id. The id is a hash of the trip's own fields plus how many identical trips
    came before it in the file, so it is the same on every run. `tz_name` is unused: Oslo's times
    carry their offset."""
    seen: Counter[str] = Counter()

    def map_row(row: Row) -> Trip | None:
        started = aware_to_utc(row.get("started_at"))
        if started is None:
            return None
        ended = aware_to_utc(row.get("ended_at"))
        start_id = identifier(row.get("start_station_id"))
        end_id = identifier(row.get("end_station_id"))
        fingerprint = (
            f"{started.isoformat()}|{ended.isoformat() if ended else ''}|{start_id}|{end_id}"
        )
        digest = hashlib.sha1(fingerprint.encode()).hexdigest()[:16]
        seen[digest] += 1
        ended, duration = _ended(started, ended, _int(row.get("duration")))
        return Trip(
            city=city,
            source=source,
            trip_id=f"{digest}-{seen[digest]}",
            started_at=started,
            ended_at=ended,
            duration_s=duration,
            start_station_id=start_id,
            end_station_id=end_id,
            start_station_name=_text(row.get("start_station_name")),
            end_station_name=_text(row.get("end_station_name")),
            start_lat=_float(row.get("start_station_latitude")),
            start_lon=_float(row.get("start_station_longitude")),
            end_lat=_float(row.get("end_station_latitude")),
            end_lon=_float(row.get("end_station_longitude")),
        )

    return map_row


def buenos_aires_mapper(city: str, source: str, tz_name: str) -> Mapper:
    """Reads only the trip, station and bike columns. `id_usuario` and `genero` are never read."""
    zone = ZoneInfo(tz_name)

    def map_row(row: Row) -> Trip | None:
        trip_id = identifier(row.get("id_recorrido"))
        started = local_to_utc(row.get("fecha_origen_recorrido"), zone)
        if trip_id is None or started is None:
            return None
        ended, duration = _ended(
            started,
            local_to_utc(row.get("fecha_destino_recorrido"), zone),
            _int(row.get("duracion_recorrido")),
        )
        return Trip(
            city=city,
            source=source,
            trip_id=trip_id,
            started_at=started,
            ended_at=ended,
            duration_s=duration,
            start_station_id=identifier(row.get("id_estacion_origen")),
            end_station_id=identifier(row.get("id_estacion_destino")),
            start_station_name=_text(row.get("nombre_estacion_origen")),
            end_station_name=_text(row.get("nombre_estacion_destino")),
            start_lat=_float(row.get("lat_estacion_origen")),
            start_lon=_float(row.get("long_estacion_origen")),
            end_lat=_float(row.get("lat_estacion_destino")),
            end_lon=_float(row.get("long_estacion_destino")),
            bike_type=_lower(row.get("modelo_bicicleta")),
        )

    return map_row


MAPPERS: dict[str, Callable[[str, str, str], Mapper]] = {
    "toronto": toronto_mapper,
    "oslo": oslo_mapper,
    "buenos_aires": buenos_aires_mapper,
}


def parse_trips(
    layout: str,
    lines: Iterable[str],
    city: str,
    source: str,
    tz_name: str,
    stats: Stats | None = None,
) -> Iterator[Trip]:
    """CSV text lines to trips. Rows without an id or a start time cannot be used: they are counted
    in `stats['skipped']` and dropped. Rows that became trips are counted in `stats['rows']`."""
    counts: Stats = stats if stats is not None else Counter()
    map_row = MAPPERS[layout](city, source, tz_name)
    for row in read_rows(lines):
        trip = map_row(row)
        if trip is None:
            counts["skipped"] = counts.get("skipped", 0) + 1
            continue
        counts["rows"] = counts.get("rows", 0) + 1
        yield trip


def zip_csv_members(path: Path) -> Iterator[tuple[str, Iterator[str]]]:
    """Each CSV inside a zip as (name, text lines), read from disk one member at a time."""
    with zipfile.ZipFile(path) as archive:
        names = sorted(
            n
            for n in archive.namelist()
            if n.lower().endswith(".csv") and not n.startswith("__MACOSX") and not n.endswith("/")
        )
        for name in names:
            with archive.open(name) as raw:
                text = (line.decode("utf-8-sig", errors="replace") for line in raw)
                yield name, text
