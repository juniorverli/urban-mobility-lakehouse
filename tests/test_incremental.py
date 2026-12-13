from datetime import UTC, date, datetime

from urban_mobility import incremental
from urban_mobility.models import StationStatus


def _status(station: str, minute: int, bikes: int = 5) -> StationStatus:
    return StationStatus(
        city="dublin",
        source="gbfs",
        station_id=station,
        reported_at=datetime(2026, 12, 1, 10, minute, tzinfo=UTC),
        bikes_available=bikes,
    )


def test_first_run_emits_everything_and_sets_cursors():
    rows = [_status("1", 0), _status("2", 5)]
    fresh, cursors = incremental.filter_new_status(rows, {})
    assert len(fresh) == 2
    assert set(cursors) == {"dublin|gbfs|1", "dublin|gbfs|2"}


def test_rerun_with_same_snapshot_emits_nothing():
    rows = [_status("1", 0), _status("2", 5)]
    _, cursors = incremental.filter_new_status(rows, {})
    fresh, again = incremental.filter_new_status(rows, cursors)
    assert fresh == []
    assert again == cursors


def test_only_changed_stations_are_emitted():
    _, cursors = incremental.filter_new_status([_status("1", 0), _status("2", 5)], {})
    fresh, updated = incremental.filter_new_status([_status("1", 0), _status("2", 10)], cursors)
    assert [r.station_id for r in fresh] == ["2"]
    assert updated["dublin|gbfs|2"].endswith("10:10:00+00:00")
    assert updated["dublin|gbfs|1"] == cursors["dublin|gbfs|1"]


def test_late_older_report_is_not_emitted():
    _, cursors = incremental.filter_new_status([_status("1", 30)], {})
    fresh, _ = incremental.filter_new_status([_status("1", 10)], cursors)
    assert fresh == []


def test_duplicates_inside_one_batch_collapse_and_input_not_mutated():
    cursors: dict[str, str] = {}
    fresh, updated = incremental.filter_new_status([_status("1", 0), _status("1", 0)], cursors)
    assert len(fresh) == 1
    assert cursors == {}
    assert updated


def test_months_to_process_orders_filters_and_limits():
    available = {"2026-03": "u3", "2026-04": "u4", "2026-05": "u5", "2025-12": "u0"}
    assert incremental.months_to_process(available, "2026-01", [], 2) == ["2026-03", "2026-04"]
    assert incremental.months_to_process(available, "2026-01", ["2026-03"], 5) == [
        "2026-04",
        "2026-05",
    ]
    assert incremental.months_to_process(available, "2026-06", [], 5) == []


def test_months_to_process_works_for_yearly_periods_and_an_end_month():
    available = {"2023": "u", "2024": "u", "2025": "u", "2026": "u"}
    assert incremental.months_to_process(available, "2024-01", [], 5, "2025-12") == ["2024", "2025"]
    assert incremental.months_to_process(available, "2024-01", ["2024"], 5, "2025-12") == ["2025"]
    months = {f"2025-{m:02d}": "u" for m in range(1, 13)}
    assert incremental.months_to_process(months, "2025-03", [], 12, "2025-05") == [
        "2025-03",
        "2025-04",
        "2025-05",
    ]


def test_plan_window_first_run_starts_at_config_and_is_capped():
    window = incremental.plan_window(
        start_date=date(2026, 1, 1), last_observed=None, today=date(2026, 12, 12)
    )
    assert window == (date(2026, 1, 1), date(2026, 1, 31))


def test_plan_window_resumes_with_overlap():
    last = datetime(2026, 12, 10, 14, tzinfo=UTC)
    window = incremental.plan_window(
        start_date=date(2026, 1, 1), last_observed=last, today=date(2026, 12, 12)
    )
    assert window == (date(2026, 12, 8), date(2026, 12, 12))


def test_plan_window_none_when_caught_up_with_lag():
    last = datetime(2026, 12, 6, 23, tzinfo=UTC)
    window = incremental.plan_window(
        start_date=date(2026, 1, 1),
        last_observed=last,
        today=date(2026, 12, 12),
        overlap_days=0,
        end_lag_days=6,
    )
    assert window == (date(2026, 12, 6), date(2026, 12, 6))
    assert (
        incremental.plan_window(
            start_date=date(2026, 12, 10),
            last_observed=None,
            today=date(2026, 12, 12),
            end_lag_days=6,
        )
        is None
    )


def test_iter_windows_walks_to_today_without_gaps():
    windows = list(
        incremental.iter_windows(
            start_date=date(2026, 11, 1), last_observed=None, today=date(2026, 12, 12)
        )
    )
    assert windows[0][0] == date(2026, 11, 1)
    assert windows[-1][1] == date(2026, 12, 12)
    for (_, end), (begin, _) in zip(windows, windows[1:], strict=False):
        assert (begin - end).days == 1


def test_iter_windows_respects_max_windows():
    windows = list(
        incremental.iter_windows(
            start_date=date(2026, 1, 1), last_observed=None, today=date(2026, 12, 12), max_windows=2
        )
    )
    assert len(windows) == 2


def test_end_date_closes_the_window():
    window = incremental.plan_window(
        start_date=date(2024, 1, 1),
        last_observed=datetime(2025, 12, 20, tzinfo=UTC),
        today=date(2026, 12, 13),
        overlap_days=0,
        end_date=date(2025, 12, 31),
    )
    assert window == (date(2025, 12, 20), date(2025, 12, 31))
    assert incremental.plan_window(
        start_date=date(2024, 1, 1),
        last_observed=datetime(2025, 12, 31, 23, tzinfo=UTC),
        today=date(2026, 12, 13),
        overlap_days=0,
        end_date=date(2025, 12, 31),
    ) == (date(2025, 12, 31), date(2025, 12, 31))


def test_a_two_year_window_is_walked_without_gaps_and_stops_at_the_end_date():
    windows = list(
        incremental.iter_windows(
            start_date=date(2024, 1, 1),
            last_observed=None,
            today=date(2026, 12, 13),
            end_lag_days=6,
            end_date=date(2025, 12, 31),
            max_windows=40,
        )
    )
    assert windows[0][0] == date(2024, 1, 1)
    assert windows[-1][1] == date(2025, 12, 31)
    for (_, end), (begin, _) in zip(windows, windows[1:], strict=False):
        assert (begin - end).days == 1


def test_a_finished_window_re_fetches_only_the_overlap():
    windows = list(
        incremental.iter_windows(
            start_date=date(2024, 1, 1),
            last_observed=datetime(2025, 12, 31, 23, tzinfo=UTC),
            today=date(2026, 12, 13),
            overlap_days=10,
            end_lag_days=6,
            end_date=date(2025, 12, 31),
        )
    )
    assert windows == [(date(2025, 12, 21), date(2025, 12, 31))]
