"""Dublin City Council cycle counters: one wide CSV per year, one row per local hour.

`Time` is `dd/mm/yyyy HH:MM` in local time and every other column is one counter channel, such as
`Clontarf - James Larkin Rd` (a site total) followed by `Clontarf - James Larkin Rd Cyclist West`
(one direction of it). Headers change when a counter is replaced (`(Replacement Counter Required
03.09.26)` is appended), so a channel is identified by its header with those notes removed and
split into a site and a direction. Missing counts are empty cells and produce no row.

The counters count every cyclist on the route. They are not bike-share trips.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from urban_mobility.models import CycleCount

TIME_FORMAT = "%d/%m/%Y %H:%M"
_REPLACEMENT_NOTE = re.compile(r"\s*\(\s*replacement[^)]*\)", re.IGNORECASE)
_DIRECTION = r"(?:North|South|East|West|IN|OUT)"
_CHILD = re.compile(
    rf"^(?P<site>.+?)\s+(?:(?P<d1>{_DIRECTION})\s+Cyclist|Cyclist\s+(?P<d2>{_DIRECTION})|"
    rf"(?P<d3>IN|OUT))$",
    re.IGNORECASE,
)
_TOTAL_SUFFIX = re.compile(r"\s+Cyclist(?:\s+Nondirectional)?$", re.IGNORECASE)


def split_counter(header: str) -> tuple[str, str, str | None]:
    """Header -> (counter name without replacement notes, site, direction or None for a total)."""
    name = re.sub(r"\s+", " ", _REPLACEMENT_NOTE.sub("", header.replace("﻿", ""))).strip()
    child = _CHILD.match(name)
    if child:
        direction = child.group("d1") or child.group("d2") or child.group("d3")
        return name, child.group("site").strip(), direction.lower()
    return name, _TOTAL_SUFFIX.sub("", name).strip(), None


def _count(value: str) -> int | None:
    text = value.strip()
    if not text:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def parse_cycle_counts(
    lines: Iterable[str], city: str, source: str, tz_name: str
) -> Iterator[CycleCount]:
    zone = ZoneInfo(tz_name)
    reader = csv.reader(lines)
    try:
        header = next(reader)
    except StopIteration:
        return
    channels = [split_counter(h) for h in header[1:]]
    seen: set[datetime] = set()
    for values in reader:
        if not values or not values[0].strip():
            continue
        try:
            naive = datetime.strptime(values[0].strip(), TIME_FORMAT)
        except ValueError:
            continue
        # The clock goes back once a year, so one local hour appears twice: second time is fold=1.
        fold = 1 if naive in seen else 0
        seen.add(naive)
        observed_at = naive.replace(tzinfo=zone, fold=fold).astimezone(UTC)
        for (name, site, direction), raw in zip(channels, values[1:], strict=False):
            cyclists = _count(raw)
            if cyclists is None:
                continue
            yield CycleCount(
                city=city,
                source=source,
                counter_name=name,
                site=site,
                direction=direction,
                observed_at=observed_at,
                cyclists=cyclists,
            )
