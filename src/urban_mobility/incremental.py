"""Incremental-loading logic, kept free of dlt so it can be unit tested.

Three mechanisms, one per kind of source:

* live snapshot feeds: a per-station cursor (`last reported_at`), so re-polling a feed that has not
  changed emits nothing;
* batch files (Dublin history, trip files, cycle counters): a list of completed periods, processed
  oldest first, a few per run, a period only marked done when all of it was read;
* weather windows: resume from the last loaded hour minus a small overlap, in bounded chunks, up
  to the end of the analysis window. The weather table is loaded with an upsert on its natural
  key, so the overlap is harmless.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

from urban_mobility.models import StationStatus, WeatherHourly


def station_cursor_key(city: str, source: str, station_id: str) -> str:
    return f"{city}|{source}|{station_id}"


def filter_new_status(
    rows: list[StationStatus], cursors: dict[str, str]
) -> tuple[list[StationStatus], dict[str, str]]:
    """Keep only snapshots newer than each station's cursor and advance the cursors.

    Rows with the same (station, reported_at) inside one batch are collapsed. The input cursor
    dict is not mutated; the updated copy is returned.
    """
    updated = dict(cursors)
    fresh: dict[str, StationStatus] = {}
    for row in rows:
        key = station_cursor_key(row.city, row.source, row.station_id)
        previous = updated.get(key)
        if previous is not None and row.reported_at <= datetime.fromisoformat(previous):
            continue
        fresh[f"{key}|{row.reported_at.isoformat()}"] = row
    for row in fresh.values():
        key = station_cursor_key(row.city, row.source, row.station_id)
        current = updated.get(key)
        if current is None or row.reported_at > datetime.fromisoformat(current):
            updated[key] = row.reported_at.isoformat()
    return list(fresh.values()), updated


def months_to_process(
    available: dict[str, str],
    start_month: str,
    completed: list[str],
    limit: int,
    end_month: str | None = None,
) -> list[str]:
    """Periods present in the source, from `start_month` to `end_month`, not yet completed, oldest
    first. Periods are sortable strings such as `2025-03` or `2025`."""
    done = set(completed)
    pending = [
        m
        for m in sorted(available)
        if m >= start_month[: len(m)]
        and m not in done
        and (end_month is None or m <= end_month[: len(m)])
    ]
    return pending[:limit]


def plan_window(
    *,
    start_date: date,
    last_observed: datetime | None,
    today: date,
    overlap_days: int = 2,
    max_span_days: int = 31,
    end_lag_days: int = 0,
    end_date: date | None = None,
) -> tuple[date, date] | None:
    """Next [begin, end] (inclusive) date window to fetch, or None when caught up. `end_date`
    closes the analysis window: nothing after it is requested."""
    if last_observed is None:
        begin = start_date
    else:
        begin = max(start_date, last_observed.astimezone(UTC).date() - timedelta(days=overlap_days))
    end = today - timedelta(days=end_lag_days)
    if end_date is not None:
        end = min(end, end_date)
    if begin > end:
        return None
    end = min(end, begin + timedelta(days=max_span_days - 1))
    return begin, end


def iter_windows(
    *,
    start_date: date,
    last_observed: datetime | None,
    today: date,
    overlap_days: int = 2,
    max_span_days: int = 31,
    end_lag_days: int = 0,
    end_date: date | None = None,
    max_windows: int = 24,
) -> Iterator[tuple[date, date]]:
    """Successive windows that walk from the resume point up to `today - end_lag_days`, or to
    `end_date` if that is earlier."""
    final = today - timedelta(days=end_lag_days)
    if end_date is not None:
        final = min(final, end_date)
    window = plan_window(
        start_date=start_date,
        last_observed=last_observed,
        today=today,
        overlap_days=overlap_days,
        max_span_days=max_span_days,
        end_lag_days=end_lag_days,
        end_date=end_date,
    )
    count = 0
    while window is not None and count < max_windows:
        yield window
        count += 1
        next_begin = window[1] + timedelta(days=1)
        if next_begin > final:
            return
        window = (next_begin, min(final, next_begin + timedelta(days=max_span_days - 1)))


def newest_observation(rows: list[WeatherHourly]) -> datetime | None:
    return max((r.observed_at for r in rows), default=None)


def as_state_timestamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def read_state_timestamp(state: dict[str, Any], key: str) -> datetime | None:
    raw = state.get(key)
    return datetime.fromisoformat(raw) if raw else None
