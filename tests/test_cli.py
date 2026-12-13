from urban_mobility import cli


def test_parts_for_iteration_runs_everything_first_then_only_fast_parts():
    parts = ["station", "status", "history", "trips", "counters", "weather"]
    assert cli.parts_for_iteration(parts, 0, 12) == set(parts)
    assert cli.parts_for_iteration(parts, 1, 12) == {"status"}
    assert cli.parts_for_iteration(parts, 11, 12) == {"status"}
    assert cli.parts_for_iteration(parts, 12, 12) == set(parts)


def test_single_run_mode_runs_everything_requested():
    assert cli.parts_for_iteration(["weather"], 5, 1) == {"weather"}


def test_slow_only_selection_has_nothing_to_do_on_fast_iterations():
    assert cli.parts_for_iteration(["weather"], 1, 12) == set()


def test_parser_accepts_documented_commands():
    parser = cli.build_parser()
    assert parser.parse_args(["ingest", "--cities", "dublin,toronto"]).cities == [
        "dublin",
        "toronto",
    ]
    assert parser.parse_args(["transform", "--select", "marts"]).select == "marts"
    assert parser.parse_args(["bootstrap"]).command == "bootstrap"


def test_every_pipeline_part_is_a_cli_default():
    from urban_mobility.pipeline import PARTS

    assert set(cli.PARTS_DEFAULT) == set(PARTS)
