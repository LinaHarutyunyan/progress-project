"""Week 2 tests for app.py, part 2: notes, config, table, recap, filters, report, reruns and growth."""
import json
import re
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pytest

from app import (AppError, Item, ItemFilter, Record, Entry, Store, build_report, main,
                 parse_config_value, validate_note)

APP = str(Path(__file__).resolve().parent / "app.py")


def feed(answers):
    it = iter(answers)
    return lambda prompt="": next(it)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "d.json"


def cli(path, *args, answers=None):
    kwargs = {"input_fn": feed(answers)} if answers is not None else {}
    return main(["--data-file", str(path), *args], **kwargs)


def stored(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sample(path):
    """Three items, three recorded days.

    completion: 12-01 = (100+0+100)/3 = 66.67   12-02 = (60+30+100)/3 = 63.33   12-04 = (100+100+50)/3 = 83.33
    """
    s = Store(path)
    s.add_item("Reading", 0, 300, "minutes")
    s.add_item("Running", 0, 20, "km")
    s.add_item("Stretching")
    s.save_record("2026-12-01", {1: ("completed", None, 45), 2: ("skipped", None), 3: ("completed", None)},
                  note="Slow start")
    s.save_record("2026-12-02", {1: ("in_progress", 60, 120), 2: ("in_progress", 30, 5), 3: ("completed", None)})
    s.save_record("2026-12-04", {1: ("completed", None, 90), 2: ("completed", None, 8), 3: ("in_progress", 50)},
                  note="Rest day")
    return s


def table_rows(output):
    """{date: [cells]} from the printed table."""
    rows = {}
    for line in output.splitlines():
        if re.match(r"\d{4}-\d{2}-\d{2}\s", line):
            day, *cells = line.split()
            rows[day] = cells
    return rows


# ================================================================ Task 6: notes

def test_record_with_note_saves_it_in_the_data_file(path):
    cli(path, "add", "Item A")
    assert cli(path, "record", "--date", "2026-12-03", "--note", "  felt   good ", answers=["c"]) == 0
    assert stored(path)["records"]["2026-12-03"]["note"] == "felt good"


def test_note_command_sets_appends_and_clears(path, capsys):
    cli(path, "add", "Item A")
    cli(path, "record", "--date", "2026-12-03", answers=["c"])
    assert stored(path)["records"]["2026-12-03"]["note"] == ""            # the note is optional
    assert cli(path, "note", "--date", "2026-12-03", "first", "idea") == 0
    assert stored(path)["records"]["2026-12-03"]["note"] == "first idea"
    assert cli(path, "note", "--date", "2026-12-03", "second") == 0       # replaces
    assert stored(path)["records"]["2026-12-03"]["note"] == "second"
    assert cli(path, "note", "--date", "2026-12-03", "--append", "third") == 0
    assert stored(path)["records"]["2026-12-03"]["note"] == "second | third"
    capsys.readouterr()
    assert cli(path, "note", "--date", "2026-12-03", "--clear") == 0
    assert "removed" in capsys.readouterr().out
    assert stored(path)["records"]["2026-12-03"]["note"] == ""
    assert cli(path, "note", "--date", "2026-12-03", "--clear") == 0
    assert "has no note" in capsys.readouterr().out


def test_note_errors(path, capsys):
    cli(path, "add", "Item A")
    cli(path, "record", "--date", "2026-12-03", answers=["c"])
    assert cli(path, "note", "--date", "2026-12-09", "x") == 1                   # no record that day
    assert "Nothing recorded" in capsys.readouterr().err
    assert cli(path, "note", "--date", "2026-12-03") == 1                        # no text
    assert cli(path, "note", "--date", "2026-12-03", "--clear", "text") == 1     # both
    assert cli(path, "note", "--date", "2026-12-03", "   ") == 1                 # only spaces
    assert cli(path, "note", "--date", "2026-12-03", "x" * 501) == 1             # too long
    assert cli(path, "note", "--date", "not-a-date", "x") == 1
    assert stored(path)["records"]["2026-12-03"]["note"] == ""


def test_note_length_limit_is_exactly_500():
    assert len(validate_note("x" * 500)) == 500
    with pytest.raises(AppError):
        validate_note("x" * 501)
    with pytest.raises(AppError):
        validate_note(5)


def test_bad_note_is_rejected_before_any_question_is_asked(path, capsys):
    cli(path, "add", "Item A")
    assert cli(path, "record", "--date", "2026-12-03", "--note", "x" * 501, answers=[]) == 1
    assert "too long" in capsys.readouterr().err
    assert "2026-12-03" not in stored(path)["records"]


def test_recording_a_day_again_keeps_its_note_unless_a_new_one_is_given(path):
    cli(path, "add", "Item A")
    cli(path, "record", "--date", "2026-12-03", "--note", "keep me", answers=["c"])
    cli(path, "record", "--date", "2026-12-03", answers=["s"])
    assert stored(path)["records"]["2026-12-03"]["note"] == "keep me"
    cli(path, "record", "--date", "2026-12-03", "--note", "new note", answers=["s"])
    assert stored(path)["records"]["2026-12-03"]["note"] == "new note"


def test_note_survives_rename_disable_and_reload(path):
    s = sample(path)
    s.rename_item(1, "Study")
    s.set_enabled(2, False)
    again = Store(path)
    assert again.records["2026-12-01"].note == "Slow start"
    assert again.records["2026-12-04"].note == "Rest day"


# ================================================================ Task 9: configuration

def test_config_defaults_when_there_is_no_file(path, capsys):
    s = Store(path)
    assert s.get_config() == {"range_days": 7, "display_mode": "detailed"}
    assert not s.config_path.exists()
    assert cli(path, "config") == 0
    out = capsys.readouterr().out
    assert "range_days" in out and "7" in out and "detailed" in out


def test_config_set_is_saved_in_its_own_file(path, capsys):
    assert cli(path, "config", "set", "range_days", "14") == 0
    assert cli(path, "config", "set", "display_mode", "COMPACT") == 0
    config_file = path.with_name("app_config.json")
    assert json.loads(config_file.read_text()) == {"range_days": 14, "display_mode": "compact"}
    assert not path.exists()                      # settings are not mixed into the data file
    assert Store(path).get_config() == {"range_days": 14, "display_mode": "compact"}


def test_config_survives_separate_program_runs(tmp_path):
    f = str(tmp_path / "d.json")

    def run(*args):
        return subprocess.run([sys.executable, APP, "--data-file", f, *args],
                              capture_output=True, text=True, cwd=tmp_path)

    assert run("config", "set", "range_days", "3").returncode == 0
    assert run("config", "set", "display_mode", "compact").returncode == 0
    shown = run("config").stdout
    assert "3" in shown and "compact" in shown


@pytest.mark.parametrize("key,value", [
    ("range_days", "0"), ("range_days", "367"), ("range_days", "-1"), ("range_days", "abc"),
    ("range_days", "2.5"), ("range_days", ""), ("display_mode", "fancy"), ("colour", "red"),
])
def test_config_rejects_bad_values_and_keeps_the_old_ones(path, key, value, capsys):
    cli(path, "config", "set", "range_days", "5")
    assert cli(path, "config", "set", key, value) == 1
    assert "Error" in capsys.readouterr().err
    assert Store(path).get_config()["range_days"] == 5


def test_parse_config_value():
    assert parse_config_value("range_days", "14") == 14
    assert parse_config_value("range_days", 14.0) == 14
    assert parse_config_value("display_mode", " Compact ") == "compact"
    with pytest.raises(AppError):
        parse_config_value("range_days", True)


def test_config_reset(path):
    cli(path, "config", "set", "range_days", "30")
    assert cli(path, "config", "reset") == 0
    assert Store(path).get_config()["range_days"] == 7


def test_corrupted_config_gives_a_clear_error_and_reset_fixes_it(path, capsys):
    sample(path)
    path.with_name("app_config.json").write_text("{oops")
    assert cli(path, "table") == 1
    err = capsys.readouterr().err
    assert "corrupted" in err and "config reset" in err
    assert cli(path, "list") == 0                      # commands that need no settings still work
    assert cli(path, "config", "reset") == 0
    assert cli(path, "table") == 0


@pytest.mark.parametrize("content", ['["a"]', '{"range_days": 0}', '{"display_mode": "x"}'])
def test_invalid_config_files_are_reported(path, content, capsys):
    path.with_name("app_config.json").write_text(content)
    assert cli(path, "config") == 1
    assert "app_config.json" in capsys.readouterr().err


def test_unknown_keys_in_the_config_file_are_ignored(path):
    path.with_name("app_config.json").write_text('{"range_days": 9, "future_option": true}')
    assert Store(path).get_config() == {"range_days": 9, "display_mode": "detailed"}


def test_config_file_option_and_data_file_must_differ(path, tmp_path):
    other = tmp_path / "my_settings.json"
    assert main(["--data-file", str(path), "--config-file", str(other), "config", "set", "range_days", "4"]) == 0
    assert json.loads(other.read_text())["range_days"] == 4
    assert main(["--data-file", str(path), "--config-file", str(path), "config"]) == 1


def test_range_days_is_the_default_for_table_and_report(path, capsys):
    sample(path)
    cli(path, "config", "set", "range_days", "3")
    capsys.readouterr()
    cli(path, "table", "--date", "2026-12-04")
    assert list(table_rows(capsys.readouterr().out)) == ["2026-12-02", "2026-12-03", "2026-12-04"]
    assert cli(path, "table", "--date", "2026-12-04", "--days", "5") == 0    # --days wins
    assert len(table_rows(capsys.readouterr().out)) == 5
    out_file = path.parent / "r.json"
    cli(path, "report", "--to", "2026-12-04", "--out", str(out_file))
    assert json.loads(out_file.read_text())["range"] == {
        "from": "2026-12-02", "to": "2026-12-04", "days": 3, "recorded_days": 2}


def test_display_mode_changes_how_results_look(path, capsys):
    sample(path)
    cli(path, "summary", "--date", "2026-12-04")
    detailed = capsys.readouterr().out
    assert "[####" in detailed
    cli(path, "config", "set", "display_mode", "compact")
    capsys.readouterr()
    cli(path, "summary", "--date", "2026-12-04")
    compact = capsys.readouterr().out
    assert "[" not in compact and "Reading: 100% (completed)" in compact
    cli(path, "table", "--date", "2026-12-04", "--days", "1")
    assert "%" not in table_rows(capsys.readouterr().out)["2026-12-04"][0]
    cli(path, "summary", "--date", "2026-12-04", "--mode", "detailed")      # flag wins over the config
    assert "[####" in capsys.readouterr().out


# ================================================================ Task 4: table

def test_table_has_one_row_per_date_and_one_column_per_item(path, capsys):
    sample(path)
    assert cli(path, "table", "--date", "2026-12-05") == 0
    out = capsys.readouterr().out
    header = next(line for line in out.splitlines() if line.startswith("Date"))
    assert all(name in header for name in ("Reading", "Running", "Stretching"))
    rows = table_rows(out)
    assert list(rows) == ["2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02",
                          "2026-12-03", "2026-12-04", "2026-12-05"]            # exactly 7, oldest first
    assert rows["2026-12-01"] == ["100%", "0%", "100%"]
    assert rows["2026-12-02"] == ["60%", "30%", "100%"]
    assert rows["2026-12-04"] == ["100%", "100%", "50%"]
    assert rows["2026-12-03"] == ["-", "-", "-"] == rows["2026-11-29"] == rows["2026-12-05"]


def test_table_days_option_and_limits(path, capsys):
    sample(path)
    cli(path, "table", "--date", "2026-12-04", "--days", "2")
    assert list(table_rows(capsys.readouterr().out)) == ["2026-12-03", "2026-12-04"]
    cli(path, "table", "--date", "2026-12-04", "--days", "1")
    assert list(table_rows(capsys.readouterr().out)) == ["2026-12-04"]
    for bad in ("0", "-3", "367"):
        assert cli(path, "table", "--days", bad) == 1
    assert cli(path, "table", "--date", "2026-02-30") == 1


def test_table_recorded_only_skips_days_without_a_record(path, capsys):
    sample(path)
    cli(path, "table", "--date", "2026-12-10", "--days", "2", "--recorded-only")
    assert list(table_rows(capsys.readouterr().out)) == ["2026-12-02", "2026-12-04"]
    cli(path, "table", "--date", "2026-12-03", "--days", "5", "--recorded-only")
    assert list(table_rows(capsys.readouterr().out)) == ["2026-12-01", "2026-12-02"]


def test_table_with_nothing_recorded_or_no_items(path, capsys):
    assert cli(path, "table") == 0
    assert "No items to show" in capsys.readouterr().out
    cli(path, "add", "Item A")
    capsys.readouterr()
    assert cli(path, "table", "--date", "2026-12-04", "--days", "3") == 0
    assert all(cells == ["-"] for cells in table_rows(capsys.readouterr().out).values())
    assert cli(path, "table", "--recorded-only") == 0
    assert "Nothing recorded yet" in capsys.readouterr().out


def test_table_shows_renamed_disabled_and_removed_items(path, capsys):
    s = sample(path)
    s.rename_item(1, "Study")
    s.set_enabled(2, False)
    s.remove_item(3)
    cli(path, "table", "--date", "2026-12-04", "--days", "1")
    out = capsys.readouterr().out
    header = next(line for line in out.splitlines() if line.startswith("Date"))
    assert "Study" in header and "Reading" not in header
    assert "Running" in header and "Stretching" in header                    # history of removed item is kept
    cli(path, "table", "--date", "2026-12-04", "--days", "1", "--enabled-only")
    header = next(line for line in capsys.readouterr().out.splitlines() if line.startswith("Date"))
    assert "Study" in header and "Running" not in header and "Stretching" not in header


def test_table_cuts_long_item_names(path, capsys):
    s = Store(path)
    s.add_item("A very long item name that would break the table")
    s.save_record("2026-12-04", {1: ("completed", None)})
    cli(path, "table", "--date", "2026-12-04", "--days", "1")
    header = next(line for line in capsys.readouterr().out.splitlines() if line.startswith("Date"))
    assert len(header) < 40 and header.rstrip().endswith(".")


# ================================================================ Task 7: recap

def test_recap_has_progress_values_amounts_and_the_note(path, capsys):
    sample(path)
    assert cli(path, "recap", "--date", "2026-12-04") == 0
    out = capsys.readouterr().out
    assert "Daily recap - 2026-12-04 (Friday)" in out
    assert "Reading" in out and "100%" in out and "amount: 90 minutes" in out
    assert "Stretching" in out and "50%" in out and "in progress" in out
    assert "Overall: 83%  (2 completed, 1 in progress, 0 skipped)" in out
    assert "Note: Rest day" in out


def test_recap_without_a_note_and_for_a_missing_day(path, capsys):
    sample(path)
    cli(path, "recap", "--date", "2026-12-02")
    assert "Note: (none)" in capsys.readouterr().out
    assert cli(path, "recap", "--date", "2026-12-03") == 1
    assert "Nothing recorded for 2026-12-03" in capsys.readouterr().err


def test_recap_shows_a_note_that_was_added_later(path, capsys):
    sample(path)
    cli(path, "note", "--date", "2026-12-02", "added afterwards")
    capsys.readouterr()
    cli(path, "recap", "--date", "2026-12-02")
    assert "Note: added afterwards" in capsys.readouterr().out


# ================================================================ Task 8: filters

def test_item_filter_object():
    flt = ItemFilter(frozenset({1, 3}), frozenset({1, 2}))
    assert [flt.allows(i) for i in (1, 2, 3)] == [True, False, False]
    assert ItemFilter().allows(99) and not ItemFilter().active
    record = Record("2026-12-04", [Entry(1, "a", "completed", 0), Entry(2, "b", "skipped", 0)], "keep")
    filtered = ItemFilter(frozenset({2})).apply(record)
    assert [e.item_id for e in filtered.entries] == [2] and filtered.note == "keep"
    assert len(record.entries) == 2                                       # the original is not changed
    assert "items 1, 3" in flt.describe() and "enabled" in flt.describe()


def test_summary_and_recap_filters(path, capsys):
    sample(path)
    cli(path, "summary", "--date", "2026-12-04", "--items", "1", "3")
    out = capsys.readouterr().out
    assert "Reading" in out and "Stretching" in out and "Running" not in out
    assert "Overall: 75%" in out                                             # (100 + 50) / 2
    cli(path, "recap", "--date", "2026-12-04", "--items", "2")
    out = capsys.readouterr().out
    assert "Running" in out and "Reading" not in out and "Note: Rest day" in out


def test_enabled_only_hides_disabled_items_from_every_view(path, capsys):
    s = sample(path)
    s.set_enabled(2, False)
    for command in (["summary", "--date", "2026-12-04"], ["recap", "--date", "2026-12-04"],
                    ["week", "--date", "2026-12-04"], ["table", "--date", "2026-12-04"]):
        cli(path, *command)
        assert "Running" in capsys.readouterr().out                           # shown by default (history)
        cli(path, *command, "--enabled-only")
        assert "Running" not in capsys.readouterr().out


def test_week_filter_changes_the_numbers(path, capsys):
    sample(path)
    cli(path, "week", "--date", "2026-12-04")
    assert "Weekly average: 71%" in capsys.readouterr().out
    cli(path, "week", "--date", "2026-12-04", "--items", "3")
    out = capsys.readouterr().out
    assert "Weekly average: 83%" in out and "Stretching" in out and "Reading" not in out    # (100+100+50)/3


def test_filter_that_matches_nothing(path, capsys):
    s = sample(path)
    s.set_enabled(1, False)
    assert cli(path, "summary", "--date", "2026-12-04", "--items", "1", "--enabled-only") == 0
    assert "match the filter" in capsys.readouterr().out
    assert cli(path, "week", "--date", "2026-12-04", "--items", "1", "--enabled-only") == 0
    assert "No matching data this week." in capsys.readouterr().out
    assert cli(path, "recap", "--date", "2026-12-04", "--items", "1", "--enabled-only") == 0
    assert "No entries match the filter." in capsys.readouterr().out


def test_unknown_item_in_a_filter_is_an_error(path, capsys):
    sample(path)
    for command in ("summary", "week", "recap", "table", "report"):
        assert cli(path, command, "--date" if command != "report" else "--to", "2026-12-04",
                   "--items", "1", "99") == 1
        assert "No item with id 99" in capsys.readouterr().err


def test_filter_also_accepts_a_removed_item_that_has_history(path, capsys):
    s = sample(path)
    s.remove_item(2)
    assert cli(path, "summary", "--date", "2026-12-04", "--items", "2") == 0
    assert "Running" in capsys.readouterr().out


# ================================================================ Task 5: report

def test_report_contents(path):
    sample(path)
    out_file = path.parent / "r.json"
    assert cli(path, "report", "--from", "2026-12-01", "--to", "2026-12-05", "--out", str(out_file)) == 0
    r = json.loads(out_file.read_text(encoding="utf-8"))
    assert r["report_version"] == 1 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["generated_on"])
    assert r["range"] == {"from": "2026-12-01", "to": "2026-12-05", "days": 5, "recorded_days": 3}
    assert r["filters"] == {"items": None, "enabled_only": False}
    assert r["overall"]["average_completion"] == 71.11
    assert r["overall"]["best_day"] == {"date": "2026-12-04", "completion": 83.33}
    assert r["overall"]["worst_day"] == {"date": "2026-12-02", "completion": 63.33}

    reading, running, stretching = r["items"]
    assert reading == {
        "item_id": 1, "name": "Reading", "enabled": True, "removed": False, "unit": "minutes",
        "recorded_days": 3, "average_percent": 86.67,
        "status_counts": {"completed": 2, "skipped": 0, "in_progress": 1},
        "amount": {"count": 3, "total": 255, "average": 85, "min": 45, "max": 120}}
    assert running["status_counts"] == {"completed": 1, "skipped": 1, "in_progress": 1}
    assert running["amount"]["total"] == 13
    assert stretching["amount"] is None and stretching["unit"] == ""

    assert [d["date"] for d in r["days"]] == ["2026-12-01", "2026-12-02", "2026-12-04"]
    assert r["days"][0]["note"] == "Slow start" and r["days"][1]["note"] == ""
    assert r["days"][2]["entries"][0] == {"item_id": 1, "name": "Reading", "status": "completed",
                                          "percent": 100.0, "amount": 90}


def test_report_range_is_inclusive_and_excludes_other_days(path):
    sample(path)
    r = build_report(Store(path), "2026-12-02", "2026-12-04")
    assert [d["date"] for d in r["days"]] == ["2026-12-02", "2026-12-04"]
    r = build_report(Store(path), "2026-12-05", "2026-12-31")
    assert r["days"] == [] and r["overall"]["average_completion"] is None
    assert r["overall"]["best_day"] is None and r["range"]["recorded_days"] == 0
    assert all(i["recorded_days"] == 0 and i["average_percent"] is None for i in r["items"])


def test_report_filters(path):
    s = sample(path)
    s.set_enabled(2, False)
    s.remove_item(3)
    everything = build_report(s, "2026-12-01", "2026-12-04")
    assert [(i["item_id"], i["enabled"], i["removed"]) for i in everything["items"]] == [
        (1, True, False), (2, False, False), (3, False, True)]
    only = build_report(s, "2026-12-01", "2026-12-04", s.make_filter([1, 3]))
    assert [i["item_id"] for i in only["items"]] == [1, 3]
    assert only["filters"] == {"items": [1, 3], "enabled_only": False}
    assert all(len(d["entries"]) == 2 for d in only["days"])
    enabled = build_report(s, "2026-12-01", "2026-12-04", s.make_filter(None, True))
    assert [i["item_id"] for i in enabled["items"]] == [1] and enabled["filters"]["enabled_only"] is True
    assert enabled["overall"]["average_completion"] == 86.67


def test_report_for_items_that_were_never_recorded_in_the_range(path):
    s = sample(path)
    s.add_item("New item")
    r = build_report(s, "2026-12-01", "2026-12-04")
    assert r["items"][-1]["name"] == "New item" and r["items"][-1]["recorded_days"] == 0


def test_report_uses_the_new_name_after_a_rename(path):
    s = sample(path)
    s.rename_item(1, "Study")
    r = build_report(s, "2026-12-01", "2026-12-04")
    assert r["items"][0]["name"] == "Study"
    assert all(d["entries"][0]["name"] == "Study" for d in r["days"])


def test_report_file_name_and_defaults(path, tmp_path, monkeypatch, capsys):
    sample(path)
    monkeypatch.chdir(tmp_path)
    assert cli(path, "report", "--from", "2026-12-01", "--to", "2026-12-04") == 0
    assert (tmp_path / "report_2026-12-01_2026-12-04.json").exists()
    assert "saved to report_2026-12-01_2026-12-04.json" in capsys.readouterr().out
    assert cli(path, "report", "--out", str(tmp_path / "sub" / "dir" / "x.json")) == 0   # folders are created
    assert (tmp_path / "sub" / "dir" / "x.json").exists()


@pytest.mark.parametrize("args", [
    ["--from", "2026-12-05", "--to", "2026-12-01"],        # start after end
    ["--from", "2000-01-01", "--to", "2026-12-01"],        # more than 3660 days
    ["--from", "nonsense"], ["--to", "2026-13-01"],
])
def test_report_rejects_bad_ranges_and_writes_nothing(path, tmp_path, args, capsys):
    sample(path)
    assert cli(path, "report", *args, "--out", str(tmp_path / "r.json")) == 1
    assert "Error" in capsys.readouterr().err
    assert not (tmp_path / "r.json").exists()


def test_report_cannot_overwrite_the_data_or_config_file(path, capsys):
    sample(path)
    cli(path, "config", "set", "range_days", "5")
    before = path.read_bytes()
    assert cli(path, "report", "--out", str(path)) == 1
    assert cli(path, "report", "--out", str(path.with_name("app_config.json"))) == 1
    assert path.read_bytes() == before


def test_running_the_same_report_again_gives_the_same_file(path):
    sample(path)
    out_file = path.parent / "r.json"
    contents = []
    for _ in range(3):
        cli(path, "report", "--from", "2026-12-01", "--to", "2026-12-31", "--out", str(out_file))
        data = json.loads(out_file.read_text(encoding="utf-8"))
        data.pop("generated_on")
        contents.append(data)
    assert contents[0] == contents[1] == contents[2]
    assert [f.name for f in path.parent.iterdir() if f.suffix == ".tmp"] == []


def test_report_keeps_non_english_names_readable(path):
    s = Store(path)
    s.add_item("Ընթերցանություն")
    s.save_record("2026-12-04", {1: ("completed", None)}, note="Լավ օր")
    out_file = path.parent / "r.json"
    cli(path, "report", "--from", "2026-12-04", "--to", "2026-12-04", "--out", str(out_file))
    text = out_file.read_text(encoding="utf-8")
    assert "Ընթերցանություն" in text and "Լավ օր" in text
    assert "Ընթերցանություն" in path.read_text(encoding="utf-8")        # the data file too


# ================================================================ Task 10: reruns and growth

def test_old_week1_file_works_with_every_new_command(path, tmp_path, capsys):
    path.write_text(json.dumps({
        "next_id": 3,
        "items": [{"id": 1, "name": "Item A"}, {"id": 2, "name": "Item B"}],
        "records": {"2026-12-01": {"date": "2026-12-01", "entries": [
            {"item_id": 1, "name": "Item A", "status": "completed", "percent": 100.0},
            {"item_id": 2, "name": "Item B", "status": "in_progress", "percent": 40.0}]}}}))
    out_file = tmp_path / "r.json"
    for command in (["table", "--date", "2026-12-01", "--days", "2"], ["recap", "--date", "2026-12-01"],
                    ["summary", "--date", "2026-12-01"], ["week", "--date", "2026-12-01"],
                    ["note", "--date", "2026-12-01", "added to an old file"],
                    ["report", "--from", "2026-12-01", "--to", "2026-12-01", "--out", str(out_file)],
                    ["config"], ["rename", "1", "Item Z"], ["disable", "2"]):
        assert cli(path, *command) == 0, command
    capsys.readouterr()
    cli(path, "recap", "--date", "2026-12-01")
    assert "Item Z" in capsys.readouterr().out
    assert json.loads(out_file.read_text())["overall"]["average_completion"] == 70.0


def _grow(path, days, items=6):
    """Many days of data, built in memory and saved once (quick)."""
    s = Store(path)
    for n in range(items):
        s.items.append(Item(n + 1, f"Item {n + 1}", True, *( (0, 100, "pts") if n % 2 == 0 else (None, None, "") )))
    s.next_id = items + 1
    start = date(2025, 1, 1)
    for i in range(days):
        day = (start + timedelta(days=i)).isoformat()
        entries = []
        for a in s.items:
            status = ("completed", "in_progress", "skipped")[(i + a.id) % 3]
            percent = 20 + (i * 7 + a.id) % 70 if status == "in_progress" else 0
            amount = (i + a.id) % 101 if a.tracks_amount() and status != "skipped" else None
            entries.append(Entry(a.id, a.name, status, percent, amount))
        s.records[day] = Record(day, entries, f"day {i}" if i % 5 == 0 else "")
    s.save()
    return s


def test_views_stay_correct_and_fast_with_a_year_of_data(path, capsys):
    s = _grow(path, 400)
    assert len(Store(path).records) == 400
    started = time.perf_counter()
    last_day = (date(2025, 1, 1) + timedelta(days=399)).isoformat()
    assert cli(path, "table", "--date", last_day) == 0
    rows = table_rows(capsys.readouterr().out)
    assert len(rows) == 7 and list(rows)[-1] == last_day                    # still exactly 7 rows
    assert all(len(cells) == 6 for cells in rows.values())
    assert cli(path, "week", "--date", last_day) == 0
    assert cli(path, "recap", "--date", last_day) == 0
    out_file = path.parent / "year.json"
    assert cli(path, "report", "--from", "2025-01-01", "--to", last_day, "--out", str(out_file)) == 0
    assert time.perf_counter() - started < 5
    r = json.loads(out_file.read_text(encoding="utf-8"))
    assert r["range"]["recorded_days"] == 400 and len(r["days"]) == 400
    assert all(i["recorded_days"] == 400 for i in r["items"])


def test_report_halves_add_up_to_the_whole(path):
    s = _grow(path, 100)
    whole = build_report(s, "2025-01-01", "2025-04-10")
    first = build_report(s, "2025-01-01", "2025-02-19")
    second = build_report(s, "2025-02-20", "2025-04-10")
    assert first["range"]["recorded_days"] + second["range"]["recorded_days"] == whole["range"]["recorded_days"] == 100
    for a, b, w in zip(first["items"], second["items"], whole["items"]):
        assert a["recorded_days"] + b["recorded_days"] == w["recorded_days"]
        for status in w["status_counts"]:
            assert a["status_counts"][status] + b["status_counts"][status] == w["status_counts"][status]


def test_everything_together_over_many_reruns(path, tmp_path):
    """Add, record, rename, disable, note, configure, table, report, again and again."""
    for name in ("Item A", "Item B", "Item C"):
        cli(path, "add", name)
    cli(path, "set-range", "1", "--min", "0", "--max", "100", "--unit", "pts")
    cli(path, "config", "set", "range_days", "7")
    start = date(2026, 1, 1)
    for i in range(90):
        day = (start + timedelta(days=i)).isoformat()
        if i == 30:
            cli(path, "rename", "2", "Item B2")
        if i == 60:
            cli(path, "disable", "3")
        answers = ["c", "50", "p", "40", "s"] if i < 60 else ["c", "50", "p", "40"]
        assert cli(path, "record", "--date", day, *(["--note", f"note {i}"] if i % 3 == 0 else []), answers=answers) == 0
        if i % 10 == 0:
            assert cli(path, "note", "--date", day, "--append", "checked") == 0
            assert cli(path, "table", "--date", day) == 0
            assert cli(path, "report", "--to", day, "--out", str(tmp_path / "r.json")) == 0
    cli(path, "record", "--date", "2026-01-01", answers=["s", "s"])           # re-record an old day

    data = stored(path)
    assert len(data["records"]) == 90 and data["next_id"] == 4
    for record in data["records"].values():
        ids = [e["item_id"] for e in record["entries"]]
        assert len(ids) == len(set(ids))
        assert all(e["name"] == "Item B2" for e in record["entries"] if e["item_id"] == 2)
    assert data["records"]["2026-01-01"]["note"] == "note 0 | checked"          # notes survive re-recording
    assert len(data["records"]["2026-01-01"]["entries"]) == 3                   # disabled item's old entry kept
    assert len(data["records"]["2026-03-31"]["entries"]) == 2
    report = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert report["range"]["to"] == "2026-03-22"   # the last day that also ran a report (day 80)
    assert sorted(f.name for f in path.parent.iterdir()) == ["app_config.json", "d.json", "r.json"]


def test_all_features_across_separate_program_runs(tmp_path):
    f = str(tmp_path / "d.json")
    report = tmp_path / "r.json"

    def run(*args, stdin=""):
        return subprocess.run([sys.executable, APP, "--data-file", f, *args],
                              input=stdin, capture_output=True, text=True, cwd=tmp_path)

    assert run("add", "Item A", "--min", "0", "--max", "100").returncode == 0
    assert run("add", "Item B").returncode == 0
    assert run("config", "set", "range_days", "3").returncode == 0
    assert run("record", "--date", "2026-12-03", "--note", "first", stdin="c\n40\np\n60\n").returncode == 0
    assert run("record", "--date", "2026-12-04", stdin="s\nc\n").returncode == 0
    assert run("note", "--date", "2026-12-04", "--append", "second").returncode == 0
    assert run("rename", "2", "Item Z").returncode == 0
    table = run("table", "--date", "2026-12-04")
    assert list(table_rows(table.stdout)) == ["2026-12-02", "2026-12-03", "2026-12-04"]
    assert "Item Z" in table.stdout
    recap = run("recap", "--date", "2026-12-04").stdout
    assert "Note: second" in recap and "Item Z" in recap
    assert run("report", "--to", "2026-12-04", "--out", str(report)).returncode == 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["range"]["from"] == "2026-12-02" and data["range"]["recorded_days"] == 2
    assert [i["name"] for i in data["items"]] == ["Item A", "Item Z"]