from datetime import UTC, datetime

from urban_mobility.sources import counters


def _rows(fixtures):
    text = (fixtures / "cycle_counts_dcc_sample.csv").read_text(encoding="utf-8-sig")
    return list(counters.parse_cycle_counts(text.splitlines(), "dublin", "dcc", "Europe/Dublin"))


def test_headers_become_site_and_direction():
    assert counters.split_counter("Charleville Mall") == (
        "Charleville Mall",
        "Charleville Mall",
        None,
    )
    assert counters.split_counter("Charleville Mall North Cyclist")[1:] == (
        "Charleville Mall",
        "north",
    )
    assert counters.split_counter("Clontarf - James Larkin Rd Cyclist West")[1:] == (
        "Clontarf - James Larkin Rd",
        "west",
    )
    assert counters.split_counter("Grove Road Totem IN")[1:] == ("Grove Road Totem", "in")


def test_replacement_notes_do_not_change_the_counter_identity():
    old = counters.split_counter("Richmond Street Outbound Cyclist North")
    new = counters.split_counter(
        "Richmond Street Outbound (Replacement Counter Required 03.09.26) Cyclist North"
    )
    assert old == new


def test_parentheses_that_belong_to_the_name_are_kept():
    name, site, direction = counters.split_counter(
        "Griffith Avenue (Lane Side) Cyclist Nondirectional"
    )
    assert site == "Griffith Avenue (Lane Side)" and direction is None


def test_empty_cells_produce_no_rows_and_counts_are_ints(fixtures):
    rows = _rows(fixtures)
    first_hour = [r for r in rows if r.observed_at == datetime(2025, 1, 1, 0, 0, tzinfo=UTC)]
    # Richmond Street has no value at 00:00, so 7 of the 9 channels report.
    assert len(first_hour) == 7
    assert all(isinstance(r.cyclists, int) for r in rows)
    totals = {r.site: r.cyclists for r in first_hour if r.direction is None}
    assert totals == {
        "Charleville Mall": 3,
        "Griffith Avenue (Lane Side)": 4,
        "Grove Road Totem": 5,
    }


def test_local_hours_become_utc_across_both_clock_changes(fixtures):
    rows = _rows(fixtures)
    mall = {
        r.observed_at: r.cyclists
        for r in rows
        if r.site == "Charleville Mall" and r.direction is None
    }
    # Winter (UTC+0): unchanged. After the spring change (30 March 2025, UTC+1): 02:00 is 01:00 UTC.
    assert mall[datetime(2025, 3, 30, 0, 0, tzinfo=UTC)] == 6
    assert mall[datetime(2025, 3, 30, 1, 0, tzinfo=UTC)] == 8
    # 26 October 2025: the 01:00 hour happens twice. First pass is 00:00 UTC, second is 01:00 UTC.
    assert mall[datetime(2025, 10, 25, 23, 0, tzinfo=UTC)] == 1
    assert mall[datetime(2025, 10, 26, 0, 0, tzinfo=UTC)] == 10
    assert mall[datetime(2025, 10, 26, 1, 0, tzinfo=UTC)] == 12


def test_no_hour_is_reported_twice_per_channel(fixtures):
    keys = [(r.counter_name, r.observed_at) for r in _rows(fixtures)]
    assert len(keys) == len(set(keys))
