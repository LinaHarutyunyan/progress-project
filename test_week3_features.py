"""Week 3 tests: target tracking, range comparison, missing-entry detection and trend logic.

All dates are in 2025 and "today" is fixed where a command uses it, so the tests give the
same result on any day. 2025-12-01 is a Monday.

The sample data (items 1-4, days 1, 2, 4, 5, 8, 9, 11 of December 2025):

    day    Reading            Running              Stretching        Journal
    12-01  completed, 30 min  skipped              in progress 40%   completed
    12-02  completed, 45 min  in progress 40%, 4   in progress 60%   completed
    12-04  completed, 60 min  completed, 6 km      completed         skipped
    12-05  completed, 80 min  completed, 8 km      completed         completed
    12-08  in progress 60%    skipped              completed         completed
    12-09  completed, 90 min  completed, 5 km      completed         completed
    12-11  completed, 60 min  completed, 10 km     in progress 70%   completed

Targets: Reading 60 minutes, Running 5 km, Stretching 80 (percent). Journal has no target.
"""
import json
import random
from datetime import date, timedelta
from pathlib import Path

import pytest

import insights
from app import AppError, Entry, Item, ItemFilter, Record, Store, build_report, main
from insights import (analyze_trend, collect_trend_points, compare_reports, explain_trend, find_missing_dates,
                      format_target, format_week_target, group_consecutive, target_progress, trends_for_items,
                      validate_target, validate_trend_options, week_target_stats)


def D(day: int) -> str:
    return f"2025-12-{day:02d}"


@pytest.fixture
def path(tmp_path):
    return tmp_path / "d.json"


def cli(path, *args):
    return main(["--data-file", str(path), *args])


def stored(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


@pytest.fixture
def fixed_today(monkeypatch):
    """Make 'today' 2025-12-14 for the commands that use it."""
    class Today(date):
        @classmethod
        def today(cls):
            return cls(2025, 12, 14)
    monkeypatch.setattr("app.date", Today)
    monkeypatch.setattr("insights.date", Today)
    return Today(2025, 12, 14)


def sample(path, with_targets=True):
    s = Store(path)
    s.add_item("Reading", 0, 300, "minutes")
    s.add_item("Running", 0, 20, "km")
    s.add_item("Stretching")
    s.add_item("Journal")
    rows = {
        1: [("completed", None, 30), ("skipped", None), ("in_progress", 40), ("completed", None)],
        2: [("completed", None, 45), ("in_progress", 40, 4), ("in_progress", 60), ("completed", None)],
        4: [("completed", None, 60), ("completed", None, 6), ("completed", None), ("skipped", None)],
        5: [("completed", None, 80), ("completed", None, 8), ("completed", None), ("completed", None)],
        8: [("in_progress", 60), ("skipped", None), ("completed", None), ("completed", None)],
        9: [("completed", None, 90), ("completed", None, 5), ("completed", None), ("completed", None)],
        11: [("completed", None, 60), ("completed", None, 10), ("in_progress", 70), ("completed", None)],
    }
    for day, values in rows.items():
        s.save_record(D(day), {i + 1: v for i, v in enumerate(values)})
    if with_targets:
        s.set_target(1, 60)
        s.set_target(2, 5)
        s.set_target(3, 80)
    return s


# ================================================================ task 1: targets

def amount_item():
    return Item(1, "Reading", True, 0, 300, "minutes")


def test_validate_target_for_an_amount_item():
    item = amount_item()
    assert validate_target(item, 60) == 60
    assert validate_target(item, 300) == 300
    for bad in (0, -5, 301, float("nan"), float("inf"), True, "60", None):
        with pytest.raises(AppError):
            validate_target(item, bad)


def test_the_target_of_an_amount_item_must_be_inside_its_range():
    item = Item(1, "Reading", True, 10, 300, "minutes")
    with pytest.raises(AppError, match="outside the allowed amount range"):
        validate_target(item, 5)


def test_validate_target_for_an_item_without_a_range_is_a_percent():
    item = Item(1, "Stretching")
    assert validate_target(item, 80) == 80
    assert validate_target(item, 100) == 100
    with pytest.raises(AppError, match="percent"):
        validate_target(item, 101)
    with pytest.raises(AppError):
        validate_target(item, 0)


def test_set_and_clear_a_target_and_it_is_saved(path):
    s = Store(path)
    s.add_item("Reading", 0, 300, "minutes")
    assert s.set_target(1, 60).target == 60
    assert Store(path).items[0].target == 60
    assert stored(path)["items"][0]["target"] == 60
    assert s.clear_target(1) is True
    assert s.clear_target(1) is False
    assert Store(path).items[0].target is None


def test_add_with_a_target(path, capsys):
    assert cli(path, "add", "Reading", "--min", "0", "--max", "300", "--unit", "minutes", "--target", "60") == 0
    assert "daily target: 60 minutes" in capsys.readouterr().out
    assert cli(path, "add", "Stretching", "--target", "80") == 0
    assert "daily target: 80%" in capsys.readouterr().out
    assert cli(path, "add", "Bad", "--target", "150") == 1
    assert cli(path, "add", "Bad2", "--min", "0", "--max", "10", "--target", "50") == 1
    assert [i["name"] for i in stored(path)["items"]] == ["Reading", "Stretching"]


def test_target_command(path, capsys):
    cli(path, "add", "Reading", "--min", "0", "--max", "300", "--unit", "minutes")
    cli(path, "add", "Stretching")
    capsys.readouterr()
    assert cli(path, "target", "1", "60") == 0
    assert "daily target 60 minutes (amount)" in capsys.readouterr().out
    assert cli(path, "target", "2", "80") == 0
    assert "daily target 80% (percent)" in capsys.readouterr().out
    cli(path, "list")
    out = capsys.readouterr().out
    assert "60 minutes" in out and "80%" in out and "Daily target" in out
    assert cli(path, "target", "1", "--clear") == 0
    assert "target removed" in capsys.readouterr().out
    assert cli(path, "target", "1", "--clear") == 0
    assert "has no target" in capsys.readouterr().out


def test_target_command_errors(path, capsys):
    cli(path, "add", "Reading", "--min", "0", "--max", "300")
    assert cli(path, "target", "1") == 1                       # no value
    assert cli(path, "target", "1", "999") == 1                # outside the range
    assert cli(path, "target", "1", "60", "--clear") == 1      # both
    assert cli(path, "target", "9", "5") == 1                  # unknown item
    assert cli(path, "target", "1", "0") == 1
    with pytest.raises(SystemExit):
        cli(path, "target", "1", "abc")
    assert stored(path)["items"][0]["target"] is None


def test_range_and_target_cannot_contradict_each_other(path):
    s = Store(path)
    s.add_item("Reading", 0, 300, "minutes", target=60)
    with pytest.raises(AppError, match="outside the new range"):
        s.set_range(1, 0, 50)
    with pytest.raises(AppError, match="Remove it first"):
        s.clear_range(1)
    assert s.set_range(1, 30, 120).max_amount == 120          # a range that still contains it is fine
    s.add_item("Stretching", target=80)
    with pytest.raises(AppError, match="percent target"):
        s.set_range(2, 0, 100)
    s.clear_target(1)
    s.clear_range(1)
    assert Store(path).items[0].max_amount is None


def test_target_progress_for_an_amount_item():
    item = Item(1, "Reading", True, 0, 300, "minutes", 60)
    done = target_progress(item, Entry(1, "Reading", "completed", 0, 45))
    assert (done.metric, done.target, done.value, done.met) == ("amount", 60, 45, False)
    assert done.percent_of_target == 75
    assert target_progress(item, Entry(1, "Reading", "completed", 0, 60)).met is True
    assert target_progress(item, Entry(1, "Reading", "completed", 0, 90)).percent_of_target == 150
    skipped = target_progress(item, Entry(1, "Reading", "skipped", 0))
    assert skipped.value == 0 and skipped.met is False         # a skipped day produced nothing
    unknown = target_progress(item, Entry(1, "Reading", "completed", 0))
    assert unknown.value is None and unknown.met is None and unknown.percent_of_target is None


def test_target_progress_for_a_percent_item_and_for_items_without_a_target():
    item = Item(1, "Stretching", True, target=80)
    assert target_progress(item, Entry(1, "Stretching", "in_progress", 60)).percent_of_target == 75
    assert target_progress(item, Entry(1, "Stretching", "completed", 0)).met is True
    assert target_progress(Item(2, "Journal"), Entry(2, "Journal", "completed", 0)) is None
    assert target_progress(None, Entry(2, "Journal", "completed", 0)) is None   # a removed item


def test_format_target():
    item = Item(1, "Reading", True, 0, 300, "minutes", 60)
    assert format_target(target_progress(item, Entry(1, "R", "completed", 0, 45)), "minutes") == \
        "target: 45/60 minutes - 75%"
    assert format_target(target_progress(item, Entry(1, "R", "completed", 0, 60)), "minutes") == \
        "target: 60/60 minutes - met"
    assert format_target(target_progress(item, Entry(1, "R", "completed", 0, 90)), "minutes") == \
        "target: 90/60 minutes - met (150%)"
    assert format_target(target_progress(item, Entry(1, "R", "completed", 0)), "minutes") == \
        "target: ?/60 minutes - no amount recorded"
    pct = Item(2, "S", True, target=80)
    assert format_target(target_progress(pct, Entry(2, "S", "in_progress", 60))) == "target: 60/80% - 75%"


def test_daily_summary_shows_target_progress(path, capsys):
    sample(path)
    assert cli(path, "summary", "--date", D(2)) == 0
    out = capsys.readouterr().out
    assert "target: 45/60 minutes - 75%" in out
    assert "target: 4/5 km - 80%" in out
    assert "target: 60/80% - 75%" in out
    assert "Targets met: 0 of 3" in out
    assert out.count("target:") == 3                                  # Journal has no target
    cli(path, "summary", "--date", D(5))
    out = capsys.readouterr().out
    assert "target: 80/60 minutes - met (133%)" in out and "Targets met: 3 of 3" in out


def test_daily_summary_handles_a_missing_amount_and_a_skipped_item(path, capsys):
    sample(path)
    cli(path, "summary", "--date", D(8))
    out = capsys.readouterr().out
    assert "target: ?/60 minutes - no amount recorded" in out        # Reading: no amount was entered
    assert "target: 0/5 km - 0%" in out                               # Running: skipped
    assert "Targets met: 1 of 2" in out                               # only the two that can be compared


def test_daily_recap_and_compact_mode_show_targets_too(path, capsys):
    sample(path)
    cli(path, "recap", "--date", D(5))
    assert "Targets met: 3 of 3" in capsys.readouterr().out
    cli(path, "summary", "--date", D(5), "--mode", "compact")
    out = capsys.readouterr().out
    assert "Reading: 100% (completed)" in out and "target: 80/60 minutes - met (133%)" in out


def test_summaries_without_any_target_look_exactly_as_before(path, capsys):
    sample(path, with_targets=False)
    cli(path, "summary", "--date", D(5))
    assert "target" not in capsys.readouterr().out.lower()
    cli(path, "week", "--date", D(5))
    out = capsys.readouterr().out
    assert "target" not in out.lower() and "Weekly average: 78%" in out


def test_weekly_summary_shows_target_progress(path, capsys):
    sample(path)
    assert cli(path, "week", "--date", D(4)) == 0
    out = capsys.readouterr().out
    assert "Weekly average: 78%" in out
    assert "Targets (daily target, averaged over the recorded days):" in out
    assert "avg 53.75/60 minutes (90% of target), met on 2 of 4 days" in out    # 30, 45, 60, 80
    assert "avg 4.5/5 km (90% of target), met on 2 of 4 days" in out            # 0 (skipped), 4, 6, 8
    assert "avg 75/80% (94% of target), met on 2 of 4 days" in out              # 40, 60, 100, 100
    assert "Journal" not in out.split("Targets (daily")[1]                       # no target, no line


def test_weekly_target_lines_for_missing_amounts(path, capsys):
    sample(path)
    cli(path, "week", "--date", D(8))
    out = capsys.readouterr().out.split("Targets (daily")[1]
    assert "avg 75/60 minutes (125% of target), met on 2 of 2 days (1 without an amount not counted)" in out
    assert "avg 5/5 km (100% of target), met on 2 of 3 days" in out
    assert "met on 2 of 3 days" in out.split("Stretching")[1]


def test_weekly_target_stats_unit():
    items = [Item(1, "Reading", True, 0, 300, "minutes", 60), Item(2, "Journal"),
             Item(3, "Never recorded", True, 0, 10, "", 5)]
    records = {D(1): Record(D(1), [Entry(1, "Reading", "completed", 0, 60)]),
               D(2): Record(D(2), [Entry(1, "Reading", "completed", 0)])}
    stats = week_target_stats(items, records, [D(1), D(2), D(3)])
    assert [s["item_id"] for s in stats] == [1, 3]                     # the Journal has no target
    reading, never = stats
    assert (reading["days_with_entry"], reading["days_compared"], reading["days_met"]) == (2, 1, 1)
    assert never["days_with_entry"] == 0 and never["average_value"] is None
    assert "no entries this week" in format_week_target(never)
    assert "no amounts recorded this week" in format_week_target({**reading, "days_compared": 0})
    only = week_target_stats(items, records, [D(1)], ItemFilter(frozenset({3})))
    assert [s["item_id"] for s in only] == [3]


def test_weekly_target_lines_follow_the_item_filter(path, capsys):
    sample(path)
    cli(path, "week", "--date", D(4), "--items", "1")
    out = capsys.readouterr().out.split("Targets (daily")[1]
    assert "Reading" in out and "Running" not in out and "Stretching" not in out


def test_a_target_applies_to_the_whole_history_when_it_changes(path, capsys):
    s = sample(path)
    s.set_target(1, 100)
    cli(path, "summary", "--date", D(5))
    assert "target: 80/100 minutes - 80%" in capsys.readouterr().out


def test_removed_and_disabled_items(path, capsys):
    s = sample(path)
    s.remove_item(1)                                                    # history stays, the target is gone
    cli(path, "summary", "--date", D(5))
    out = capsys.readouterr().out
    assert "Reading" in out and "target: 80/60" not in out
    s.set_enabled(2, False)
    cli(path, "summary", "--date", D(5))
    assert "target: 8/5 km - met (160%)" in capsys.readouterr().out    # a disabled item keeps its target


# ================================================================ task 2: compare two ranges

def reports(path, a=(1, 5), b=(8, 14), flt=None):
    s = Store(path)
    return (build_report(s, D(a[0]), D(a[1]), flt), build_report(s, D(b[0]), D(b[1]), flt))


def test_compare_reports_per_item_and_overall(path):
    sample(path)
    result = compare_reports(*reports(path))
    by_name = {r["name"]: r for r in result["items"]}
    assert by_name["Reading"]["a_average"] == 100 and by_name["Reading"]["b_average"] == 86.67
    assert by_name["Reading"]["change"] == -13.33 and by_name["Reading"]["direction"] == "down"
    assert (by_name["Running"]["a_average"], by_name["Running"]["b_average"], by_name["Running"]["change"]) == (60, 66.67, 6.67)
    assert (by_name["Stretching"]["a_average"], by_name["Stretching"]["b_average"], by_name["Stretching"]["change"]) == (75, 90, 15)
    assert (by_name["Journal"]["change"], by_name["Journal"]["direction"]) == (25, "up")
    assert result["overall"] == {"a_average": 77.5, "b_average": 85.83, "change": 8.33, "direction": "up"}
    assert result["a"]["recorded_days"] == 4 and result["b"]["recorded_days"] == 3


def test_compare_reports_amount_averages(path):
    sample(path)
    by_name = {r["name"]: r for r in compare_reports(*reports(path))["items"]}
    assert (by_name["Reading"]["a_amount_average"], by_name["Reading"]["b_amount_average"]) == (53.75, 75)
    assert by_name["Reading"]["amount_change"] == 21.25
    assert by_name["Running"]["amount_change"] == 1.5
    assert by_name["Stretching"]["a_amount_average"] is None and by_name["Stretching"]["amount_change"] is None


def test_compare_the_same_range_with_itself_changes_nothing(path):
    sample(path)
    result = compare_reports(*reports(path, a=(1, 5), b=(1, 5)))
    assert all(r["change"] == 0 and r["direction"] == "same" for r in result["items"])
    assert result["overall"]["change"] == 0 and result["overall"]["direction"] == "same"


def test_compare_when_one_range_has_no_data(path):
    sample(path)
    result = compare_reports(*reports(path, a=(1, 5), b=(20, 25)))
    assert result["overall"]["b_average"] is None and result["overall"]["change"] is None
    assert result["overall"]["direction"] == "n/a"
    assert all(r["change"] is None and r["direction"] == "n/a" for r in result["items"])


def test_compare_item_that_only_exists_in_one_range(path):
    s = sample(path)
    s.add_item("New habit")
    s.save_record(D(12), {5: ("completed", None)})
    result = compare_reports(*reports(path))
    new = [r for r in result["items"] if r["name"] == "New habit"][0]
    assert new["a_average"] is None and new["b_average"] == 100 and new["change"] is None
    assert (new["a_days"], new["b_days"]) == (0, 1)


def test_compare_includes_removed_items_and_uses_the_newest_name(path):
    s = sample(path)
    s.rename_item(4, "Diary")
    s.remove_item(3)
    result = compare_reports(*reports(path))
    names = {r["item_id"]: r["name"] for r in result["items"]}
    assert names[4] == "Diary" and names[3] == "Stretching"


def test_compare_respects_the_filter(path):
    s = sample(path)
    result = compare_reports(*reports(path, flt=s.make_filter([1, 2])))
    assert [r["item_id"] for r in result["items"]] == [1, 2]
    assert result["overall"]["a_average"] == 80 and result["overall"]["b_average"] == 76.67   # (30 + 100 + 100) / 3


def test_compare_command_output(path, capsys):
    sample(path)
    assert cli(path, "compare", "--a", D(1), D(5), "--b", D(8), D(14)) == 0
    out = capsys.readouterr().out
    assert "A: 2025-12-01 to 2025-12-05 - 4 recorded days" in out
    assert "B: 2025-12-08 to 2025-12-14 - 3 recorded days" in out
    reading = next(line for line in out.splitlines() if line.startswith("Reading"))
    assert "100%" in reading and "87%" in reading and "-13.3 down" in reading
    overall = next(line for line in out.splitlines() if line.startswith("Overall completion"))
    assert "78%" in overall and "86%" in overall and "+8.3 up" in overall
    assert "Reading: 53.75 -> 75 minutes (+21.25)" in out
    assert "Overall change: +8.3 percentage points (up)." in out


def test_compare_command_with_filters(path, capsys):
    sample(path)
    assert cli(path, "compare", "--a", D(1), D(5), "--b", D(8), D(14), "--items", "1") == 0
    out = capsys.readouterr().out
    assert "Filter: items 1" in out and "Running" not in out and "Journal" not in out


def test_compare_last_days_with_the_days_before(path, capsys, fixed_today):
    sample(path)                                                       # today = 2025-12-14
    assert cli(path, "compare", "--last", "7") == 0
    out = capsys.readouterr().out
    assert "A: 2025-12-01 to 2025-12-07" in out and "B: 2025-12-08 to 2025-12-14" in out
    assert "+8.3 up" in out
    cli(path, "config", "set", "range_days", "7")
    capsys.readouterr()
    assert cli(path, "compare") == 0                                   # default length from the settings
    assert "B: 2025-12-08 to 2025-12-14" in capsys.readouterr().out


def test_compare_with_no_data_says_so(path, capsys):
    sample(path)
    assert cli(path, "compare", "--a", D(1), D(5), "--b", "2025-12-20", "2025-12-25") == 0
    out = capsys.readouterr().out
    assert "0 recorded days" in out and "cannot be calculated" in out


@pytest.mark.parametrize("args", [
    ["--a", D(1), D(5)],                                               # only one range
    ["--b", D(1), D(5)],
    ["--a", D(1), D(5), "--b", D(8), D(14), "--last", "7"],            # both ways at once
    ["--a", D(5), D(1), "--b", D(8), D(14)],                           # start after end
    ["--a", D(1), D(5), "--b", D(14), D(8)],
    ["--a", D(1), "2025-13-01", "--b", D(8), D(14)],                   # bad date
    ["--last", "0"], ["--last", "400"],
    ["--a", D(1), D(5), "--b", D(8), D(14), "--items", "99"],          # unknown item
])
def test_compare_bad_input_is_an_error(path, args, capsys):
    sample(path)
    assert cli(path, "compare", *args) == 1
    assert "Error" in capsys.readouterr().err


# ================================================================ task 3: missing entries

RECORDED = {1, 2, 4, 5, 8, 9, 11}


def test_find_missing_dates():
    records = {D(d): Record(D(d), [Entry(1, "x", "completed", 0)]) for d in RECORDED}
    result = find_missing_dates(records, D(1), D(14), today=date(2025, 12, 14))
    assert result["missing"] == [D(3), D(6), D(7), D(10), D(12), D(13), D(14)]
    assert (result["days"], result["checked_days"], result["recorded_days"], result["future_days"]) == (14, 14, 7, 0)


def test_dates_after_today_are_not_missing_yet():
    records = {D(d): Record(D(d), [Entry(1, "x", "completed", 0)]) for d in RECORDED}
    result = find_missing_dates(records, D(1), D(14), today=date(2025, 12, 10))
    assert result["missing"] == [D(3), D(6), D(7), D(10)]
    assert (result["checked_days"], result["future_days"]) == (10, 4)
    nothing = find_missing_dates(records, D(1), D(14), today=date(2025, 11, 30))
    assert nothing["checked_days"] == 0 and nothing["missing"] == []


def test_every_day_recorded_means_nothing_is_missing():
    records = {D(d): Record(D(d), [Entry(1, "x", "completed", 0)]) for d in range(1, 8)}
    result = find_missing_dates(records, D(1), D(7), today=date(2025, 12, 20))
    assert result["missing"] == [] and result["recorded_days"] == 7


def test_a_single_day_range_and_an_empty_store():
    assert find_missing_dates({}, D(3), D(3), today=date(2025, 12, 20))["missing"] == [D(3)]
    assert find_missing_dates({}, D(1), D(3), today=date(2025, 12, 20))["recorded_days"] == 0


def test_a_record_without_entries_counts_as_missing():
    records = {D(1): Record(D(1), [])}
    assert find_missing_dates(records, D(1), D(1), today=date(2025, 12, 20))["missing"] == [D(1)]


def test_missing_with_an_item_filter():
    records = {D(1): Record(D(1), [Entry(1, "a", "completed", 0)]),
               D(2): Record(D(2), [Entry(1, "a", "completed", 0), Entry(2, "b", "completed", 0)]),
               D(3): Record(D(3), [Entry(2, "b", "completed", 0)])}
    flt = ItemFilter(frozenset({2}))
    result = find_missing_dates(records, D(1), D(3), flt, today=date(2025, 12, 20))
    assert result["missing"] == [D(1)]
    assert find_missing_dates(records, D(1), D(3), today=date(2025, 12, 20))["missing"] == []


def test_range_checks():
    with pytest.raises(AppError, match="after the end"):
        find_missing_dates({}, D(5), D(1))
    with pytest.raises(AppError, match="too long"):
        find_missing_dates({}, "2000-01-01", "2026-01-01")


def test_group_consecutive():
    assert group_consecutive([]) == []
    assert group_consecutive([D(3)]) == [(D(3), D(3), 1)]
    assert group_consecutive([D(3), D(4), D(5), D(9), D(11), D(12)]) == [
        (D(3), D(5), 3), (D(9), D(9), 1), (D(11), D(12), 2)]
    assert group_consecutive(["2025-12-31", "2026-01-01"]) == [("2025-12-31", "2026-01-01", 2)]   # across a year


def test_missing_command_lists_the_dates(path, capsys):
    sample(path)
    assert cli(path, "missing", "--from", D(1), "--to", D(11)) == 0
    out = capsys.readouterr().out
    assert "Missing entries - 2025-12-01 to 2025-12-11 (11 days)" in out
    assert "2025-12-03 (Wed)" in out and "2025-12-06 (Sat)" in out and "2025-12-10 (Wed)" in out
    assert "2025-12-04" not in out
    assert "Missing: 4 of 11 days (36%). Recorded: 7." in out


def test_missing_command_ranges_option(path, capsys):
    sample(path)
    assert cli(path, "missing", "--from", D(1), "--to", D(11), "--ranges") == 0
    out = capsys.readouterr().out
    assert "2025-12-06 .. 2025-12-07 (2 days)" in out
    assert "  2025-12-03\n" in out and "  2025-12-10\n" in out


def test_missing_command_with_nothing_missing(path, capsys):
    sample(path)
    assert cli(path, "missing", "--from", D(4), "--to", D(5)) == 0
    assert "No missing dates" in capsys.readouterr().out


def test_missing_command_ignores_the_future(path, capsys, fixed_today):
    sample(path)                                                       # today = 2025-12-14
    cli(path, "missing", "--from", D(11), "--to", "2025-12-20")
    out = capsys.readouterr().out
    assert "(6 days after today are not counted)" in out
    assert "2025-12-12" in out and "2025-12-14" in out and "2025-12-15" not in out


def test_missing_command_defaults_to_the_last_range_days(path, capsys, fixed_today):
    sample(path)
    cli(path, "config", "set", "range_days", "5")
    capsys.readouterr()
    assert cli(path, "missing") == 0
    out = capsys.readouterr().out
    assert "2025-12-10 to 2025-12-14 (5 days)" in out and "Missing: 4 of 5 days" in out


def test_missing_command_with_a_filter(path, capsys):
    s = sample(path)
    s.add_item("Rare")
    s.save_record(D(9), {5: ("completed", None)})
    cli(path, "missing", "--from", D(8), "--to", D(10), "--items", "5")
    out = capsys.readouterr().out
    assert "Filter: items 5" in out and "2025-12-08" in out and "2025-12-10" in out
    assert "2025-12-09" not in out


def test_missing_command_errors(path, capsys):
    sample(path)
    for args in (["--from", D(5), "--to", D(1)], ["--from", "nonsense"], ["--to", "2025-02-30"],
                 ["--from", "1990-01-01", "--to", D(1)], ["--items", "42"]):
        assert cli(path, "missing", *args) == 1
        assert "Error" in capsys.readouterr().err


# ================================================================ tasks 4 and 5: trends

def pts(*values):
    return [(D(i + 1), v) for i, v in enumerate(values)]


def test_improving_trend():
    r = analyze_trend(pts(40, 40, 70, 90, 100))
    assert r.label == "improving"
    assert (r.older_average, r.newer_average, r.change) == (40, 95, 55)
    assert [p for _, p in r.ignored] == [70]                          # the middle value is not used


def test_declining_trend():
    r = analyze_trend(pts(100, 90, 50, 30, 20))
    assert r.label == "declining" and r.change == -70


def test_stable_trend():
    r = analyze_trend(pts(50, 52, 51, 49, 50))
    assert r.label == "stable" and abs(r.change) < 5


def test_the_threshold_is_the_boundary():
    assert analyze_trend(pts(50, 50, 55, 55), threshold=5).label == "improving"        # change = +5 exactly
    assert analyze_trend(pts(50, 50, 54.9, 54.9), threshold=5).label == "stable"
    assert analyze_trend(pts(55, 55, 50, 50), threshold=5).label == "declining"        # change = -5 exactly
    assert analyze_trend(pts(55, 55, 50.1, 50.1), threshold=5).label == "stable"
    assert analyze_trend(pts(50, 50, 60, 60), threshold=20).label == "stable"          # a bigger threshold
    assert analyze_trend(pts(50, 50, 52, 52), threshold=1).label == "improving"        # a smaller one


def test_zero_change_is_always_stable_even_with_threshold_zero():
    assert analyze_trend(pts(50, 50, 50), threshold=0).label == "stable"
    assert analyze_trend(pts(50, 60, 70), threshold=0).label == "improving"


def test_not_enough_data():
    for values in ((), (50,), (50, 80)):
        r = analyze_trend(pts(*values))
        assert r.label == "not enough data" and r.change is None and r.older == []


def test_exactly_three_values_compare_the_first_with_the_last():
    r = analyze_trend(pts(10, 99, 90))
    assert r.label == "improving" and r.change == 80
    assert [p for _, p in r.ignored] == [99]


def test_even_numbers_of_values_use_all_of_them():
    r = analyze_trend(pts(10, 20, 80, 90))
    assert r.ignored == [] and r.older_average == 15 and r.newer_average == 85


def test_validate_trend_options():
    assert validate_trend_options(5, 5) == (5, 5.0)
    assert validate_trend_options(3, 0) == (3, 0.0)
    assert validate_trend_options(60, 100) == (60, 100.0)
    for window, threshold in ((2, 5), (61, 5), (True, 5), (5.5, 5), (5, -1), (5, 101), (5, float("nan")), (5, True)):
        with pytest.raises(AppError):
            validate_trend_options(window, threshold)


def test_collect_trend_points_takes_the_last_values_up_to_the_end_date(path):
    s = sample(path, with_targets=False)
    points = collect_trend_points(s.items, s.records, D(11), 5)
    assert points[3] == [(D(4), 100), (D(5), 100), (D(8), 100), (D(9), 100), (D(11), 70)]
    assert points[1] == [(D(4), 100), (D(5), 100), (D(8), 60), (D(9), 100), (D(11), 100)]
    earlier = collect_trend_points(s.items, s.records, D(5), 5)
    assert earlier[3] == [(D(1), 40), (D(2), 60), (D(4), 100), (D(5), 100)]          # nothing after the end date
    assert collect_trend_points(s.items, s.records, D(11), 3)[3] == [(D(8), 100), (D(9), 100), (D(11), 70)]


def test_old_values_beyond_the_window_do_not_matter():
    from insights import collect_trend_points as collect
    item = Item(1, "x")
    records = {D(d): Record(D(d), [Entry(1, "x", "in_progress", 100 if d <= 5 else 10)]) for d in range(1, 11)}
    points = collect([item], records, D(10), 5)[1]
    assert [p for _, p in points] == [10, 10, 10, 10, 10]
    assert analyze_trend(points).label == "stable"


def test_trends_for_items(path):
    s = sample(path, with_targets=False)
    rows = {item.name: result for item, result in trends_for_items(s.items, s.records, D(11))}
    assert rows["Stretching"].label == "declining" and rows["Stretching"].change == -15
    assert rows["Reading"].label == "stable"                           # 100, 100, 60, 100, 100: the 60 is the middle value
    assert rows["Journal"].label == "improving" and rows["Journal"].change == 50   # 0, 100, 100, 100, 100
    flt = s.make_filter([3])
    assert [i.name for i, _ in trends_for_items(s.items, s.records, D(11), flt=flt)] == ["Stretching"]
    with pytest.raises(AppError):
        trends_for_items(s.items, s.records, D(11), window=2)


def test_an_item_with_too_few_values_is_not_enough_data(path):
    s = sample(path, with_targets=False)
    s.add_item("Newcomer")
    s.save_record(D(12), {5: ("completed", None)})
    s.save_record(D(13), {5: ("skipped", None)})
    rows = {item.name: result for item, result in trends_for_items(s.items, s.records, D(13))}
    assert rows["Newcomer"].label == "not enough data" and len(rows["Newcomer"].points) == 2


def test_explain_trend_shows_the_values_that_caused_the_decision():
    lines = explain_trend("Reading", analyze_trend(pts(40, 40, 70, 90, 100)))
    text = "\n".join(lines)
    assert lines[0] == "Reading: improving"
    assert "values used (the last 5 recorded): 2025-12-01 40%, 2025-12-02 40%, 2025-12-03 70%, 2025-12-04 90%, 2025-12-05 100%" in text
    assert "older half:  2025-12-01 40%, 2025-12-02 40% -> average 40.0%" in text
    assert "newer half:  2025-12-04 90%, 2025-12-05 100% -> average 95.0%" in text
    assert "not used (middle value): 2025-12-03 70%" in text
    assert "change = newer average - older average = +55.0 points" in text
    assert "rule: improving if the change is at least +5, declining if it is at most -5, otherwise stable" in text
    assert "decision: +55.0 >= +5, so the trend is improving" in text


def test_explain_trend_for_declining_stable_and_not_enough_data():
    assert "decision: -70.0 <= -5, so the trend is declining" in "\n".join(
        explain_trend("x", analyze_trend(pts(100, 90, 50, 30, 20))))
    stable = "\n".join(explain_trend("x", analyze_trend(pts(50, 52, 51, 49))))
    assert "is between -5 and +5, so the trend is stable" in stable and "not used" not in stable
    few = "\n".join(explain_trend("x", analyze_trend(pts(50, 60))))
    assert "not enough data" in few and "2025-12-01 50%, 2025-12-02 60%" in few and "at least 3" in few
    assert "values found: none" in "\n".join(explain_trend("x", analyze_trend([])))


def test_explanation_uses_the_threshold_that_was_given():
    text = "\n".join(explain_trend("x", analyze_trend(pts(50, 50, 60, 60), threshold=20)))
    assert "at least +20" in text and "between -20 and +20" in text


def test_trend_command(path, capsys):
    sample(path, with_targets=False)
    assert cli(path, "trend", "--date", D(11)) == 0
    out = capsys.readouterr().out
    assert "Trends up to 2025-12-11 (last 5 recorded values per item, threshold 5 points)" in out
    stretching = next(line for line in out.splitlines() if line.startswith("Stretching"))
    assert "declining" in stretching and "-15.0" in stretching and "100, 100, 100, 100, 70" in stretching
    assert "stable" in next(line for line in out.splitlines() if line.startswith("Reading"))
    assert "Add --explain" in out and "How each decision was made" not in out


def test_trend_command_explain(path, capsys):
    sample(path, with_targets=False)
    assert cli(path, "trend", "--date", D(11), "--explain", "--items", "3") == 0
    out = capsys.readouterr().out
    assert "How each decision was made:" in out and "Filter: items 3" in out
    assert "Stretching: declining" in out
    assert "values used (the last 5 recorded): 2025-12-04 100%, 2025-12-05 100%, 2025-12-08 100%, 2025-12-09 100%, 2025-12-11 70%" in out
    assert "older half:  2025-12-04 100%, 2025-12-05 100% -> average 100.0%" in out
    assert "newer half:  2025-12-09 100%, 2025-12-11 70% -> average 85.0%" in out
    assert "not used (middle value): 2025-12-08 100%" in out
    assert "decision: -15.0 <= -5, so the trend is declining" in out
    assert "Reading" not in out


def test_trend_command_options(path, capsys):
    sample(path, with_targets=False)
    cli(path, "trend", "--date", D(11), "--items", "3", "--threshold", "20")
    assert "stable" in capsys.readouterr().out                         # -15 is inside +-20
    cli(path, "trend", "--date", D(11), "--items", "3", "--window", "3")
    out = capsys.readouterr().out
    assert "last 3 recorded values" in out and "100, 100, 70" in out
    cli(path, "trend", "--date", D(2), "--items", "3")
    assert "not enough data" in capsys.readouterr().out                # only two values by 12-02


def test_trend_command_enabled_only(path, capsys):
    s = sample(path, with_targets=False)
    s.set_enabled(3, False)
    cli(path, "trend", "--date", D(11))
    assert "Stretching" in capsys.readouterr().out                      # the history of a disabled item is shown
    cli(path, "trend", "--date", D(11), "--enabled-only")
    assert "Stretching" not in capsys.readouterr().out


def test_trend_command_with_no_items(path, capsys):
    assert cli(path, "trend") == 0
    assert "No items to show." in capsys.readouterr().out


def test_trend_command_errors(path, capsys):
    sample(path)
    for args in (["--window", "2"], ["--window", "61"], ["--threshold", "-1"], ["--threshold", "101"],
                 ["--date", "nonsense"], ["--items", "77"]):
        assert cli(path, "trend", *args) == 1
        assert "Error" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli(path, "trend", "--window", "abc")


def test_trends_stay_correct_with_a_long_history(path):
    s = Store(path)
    s.add_item("Item A")
    rng = random.Random(7)
    start = date(2024, 1, 1)
    values = []
    for i in range(400):
        percent = rng.randint(1, 99)
        values.append(percent)
        s.records[(start + timedelta(days=i)).isoformat()] = Record(
            (start + timedelta(days=i)).isoformat(), [Entry(1, "Item A", "in_progress", percent)])
    s.save()
    rows = trends_for_items(Store(path).items, Store(path).records, (start + timedelta(days=399)).isoformat())
    result = rows[0][1]
    assert [p for _, p in result.points] == values[-5:]
    expected = (sum(values[-2:]) / 2) - (sum(values[-5:-3]) / 2)
    assert result.change == pytest.approx(expected)


# ================================================================ old files and schema

def test_a_week_2_file_without_targets_still_works(path, capsys):
    path.write_text(json.dumps({
        "version": 2, "next_id": 2,
        "items": [{"id": 1, "name": "Item A", "enabled": True, "min_amount": 0, "max_amount": 10, "unit": "km"}],
        "records": {D(1): {"date": D(1), "note": "", "entries": [
            {"item_id": 1, "name": "Item A", "status": "completed", "percent": 100.0, "amount": 5}]}}}))
    assert Store(path).items[0].target is None
    for command in (["summary", "--date", D(1)], ["week", "--date", D(1)], ["trend", "--date", D(1)],
                    ["missing", "--from", D(1), "--to", D(2)], ["compare", "--a", D(1), D(1), "--b", D(1), D(1)],
                    ["target", "1", "5"], ["list"]):
        assert cli(path, *command) == 0, command
    assert stored(path)["version"] == 3 and stored(path)["items"][0]["target"] == 5