"""Week 2 tests for app.py (stage 1: safe storage, rename, disable/enable, amount + range)."""
import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from app import AppError, Entry, SCHEMA_VERSION, Store, main, parse_amount, validate_range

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


# ================================================================ Task 1: rename

def test_rename_changes_item_and_all_history(path):
    s = Store(path)
    s.add_item("Item A")
    s.add_item("Item B")
    for day in ("2026-12-01", "2026-12-02", "2026-12-03"):
        s.save_record(day, {1: ("completed", None), 2: ("skipped", None)})
    old, item, updated = s.rename_item(1, "  Item   Z ")
    assert (old, item.name, updated) == ("Item A", "Item Z", 3)
    assert all(r.entries[0].name == "Item Z" for r in s.records.values())
    assert s.records["2026-12-02"].entries[1].name == "Item B"  # other items untouched


def test_rename_is_reflected_in_summaries(path):
    s = Store(path)
    s.add_item("Item A")
    s.save_record("2026-12-01", {1: ("completed", None)})
    s.rename_item(1, "Item Z")
    s.save_record("2026-12-02", {1: ("completed", None)})
    # one item, not two, even though the name changed between the two days
    assert list(s.weekly_stats("2026-12-02")["per_item"]) == ["Item Z"]


def test_rename_survives_reload(path):
    s = Store(path)
    s.add_item("Item A")
    s.save_record("2026-12-01", {1: ("completed", None)})
    s.rename_item(1, "Item Z")
    s2 = Store(path)
    assert s2.items[0].name == "Item Z"
    assert s2.records["2026-12-01"].entries[0].name == "Item Z"


def test_rename_rejects_duplicates_empty_and_unknown(path):
    s = Store(path)
    s.add_item("Item A")
    s.add_item("Item B")
    with pytest.raises(AppError):
        s.rename_item(1, "item b")
    with pytest.raises(AppError):
        s.rename_item(1, "   ")
    with pytest.raises(AppError):
        s.rename_item(99, "x")
    assert s.items[0].name == "Item A"


def test_rename_only_changing_case_is_allowed(path):
    s = Store(path)
    s.add_item("item a")
    s.rename_item(1, "Item A")
    assert s.items[0].name == "Item A"


def test_rename_to_same_name_changes_nothing(path):
    s = Store(path)
    s.add_item("Item A")
    old, item, updated = s.rename_item(1, "Item A")
    assert old == item.name and updated == 0


def test_rename_cli(path, capsys):
    cli(path, "add", "Item A")
    capsys.readouterr()
    assert cli(path, "rename", "1", "Item", "Z") == 0
    assert "Item A -> Item Z" in capsys.readouterr().out
    assert cli(path, "rename", "9", "x") == 1
    assert "No item with id 9" in capsys.readouterr().err


# ================================================================ Task 2: disable / enable

def test_disabled_item_is_not_asked_in_record(path, capsys):
    cli(path, "add", "Item A")
    cli(path, "add", "Item B")
    assert cli(path, "disable", "1") == 0
    # only ONE answer is supplied: only Item B may be asked
    assert cli(path, "record", "--date", "2026-12-03", answers=["c"]) == 0
    entries = stored(path)["records"]["2026-12-03"]["entries"]
    assert [e["item_id"] for e in entries] == [2]


def test_disabled_item_is_kept_and_marked_in_list(path, capsys):
    cli(path, "add", "Item A")
    cli(path, "disable", "1")
    capsys.readouterr()
    cli(path, "list")
    out = capsys.readouterr().out
    assert "Item A" in out and "disabled" in out
    assert stored(path)["items"][0]["enabled"] is False


def test_enable_brings_the_item_back(path):
    cli(path, "add", "Item A")
    cli(path, "add", "Item B")
    cli(path, "disable", "1")
    cli(path, "enable", "1")
    assert cli(path, "record", "--date", "2026-12-03", answers=["c", "s"]) == 0
    assert [e["item_id"] for e in stored(path)["records"]["2026-12-03"]["entries"]] == [1, 2]


def test_disable_twice_and_unknown_id(path, capsys):
    cli(path, "add", "Item A")
    cli(path, "disable", "1")
    capsys.readouterr()
    assert cli(path, "disable", "1") == 0
    assert "already disabled" in capsys.readouterr().out
    assert cli(path, "disable", "42") == 1
    assert cli(path, "enable", "42") == 1


def test_record_with_every_item_disabled_is_an_error(path, capsys):
    cli(path, "add", "Item A")
    cli(path, "disable", "1")
    capsys.readouterr()
    assert cli(path, "record", answers=[]) == 1
    assert "disabled" in capsys.readouterr().err


def test_recording_a_day_again_keeps_entries_of_disabled_items(path):
    cli(path, "add", "Item A")
    cli(path, "add", "Item B")
    cli(path, "record", "--date", "2026-12-03", answers=["c", "p", "40"])
    cli(path, "disable", "1")
    cli(path, "record", "--date", "2026-12-03", answers=["s"])  # only Item B is asked
    entries = {e["item_id"]: e for e in stored(path)["records"]["2026-12-03"]["entries"]}
    assert entries[1]["status"] == "completed"     # old entry of the disabled item survived
    assert entries[2]["status"] == "skipped"       # new answer for the enabled item


def test_history_of_a_disabled_item_stays_in_summaries(path, capsys):
    cli(path, "add", "Item A")
    cli(path, "record", "--date", "2026-12-03", answers=["c"])
    cli(path, "disable", "1")
    capsys.readouterr()
    assert cli(path, "summary", "--date", "2026-12-03") == 0
    assert "Item A" in capsys.readouterr().out


# ================================================================ Task 3: amount + range

def test_add_with_range_and_unit(path, capsys):
    assert cli(path, "add", "Item A", "--min", "0", "--max", "300", "--unit", "minutes") == 0
    assert "0-300 minutes" in capsys.readouterr().out
    item = stored(path)["items"][0]
    assert (item["min_amount"], item["max_amount"], item["unit"]) == (0, 300, "minutes")


@pytest.mark.parametrize("args", [
    ["--min", "5", "--max", "1"],      # min > max
    ["--min", "5"],                    # only one limit
    ["--max", "5"],
    ["--unit", "minutes"],             # unit without a range
])
def test_add_rejects_bad_ranges(path, args, capsys):
    assert cli(path, "add", "Item A", *args) == 1
    assert "Error" in capsys.readouterr().err
    assert not Path(path).exists()


@pytest.mark.parametrize("args", [["--min", "abc", "--max", "5"], ["--min", "0", "--max", "inf"]])
def test_add_rejects_non_numbers_in_range(path, args):
    with pytest.raises(SystemExit) as exc:
        cli(path, "add", "Item A", *args)
    assert exc.value.code == 2


def test_validate_range_rules():
    assert validate_range(0, 10) == (0, 10)
    assert validate_range(5, 5) == (5, 5)
    with pytest.raises(AppError):
        validate_range(10, 0)
    with pytest.raises(AppError):
        validate_range(float("nan"), 3)
    with pytest.raises(AppError):
        validate_range(True, 3)


@pytest.mark.parametrize("text,expected", [("25", 25), ("0", 0), ("300", 300), (" 7.5 ", 7.5), ("", None)])
def test_parse_amount_valid(text, expected):
    assert parse_amount(text, 0, 300) == expected


@pytest.mark.parametrize("text", ["-1", "301", "abc", "nan", "inf", "1e999"])
def test_parse_amount_invalid(text):
    with pytest.raises(AppError):
        parse_amount(text, 0, 300)


def test_record_asks_for_an_amount_and_reasks_until_valid(path, capsys):
    cli(path, "add", "Item A", "--min", "0", "--max", "300", "--unit", "minutes")
    cli(path, "add", "Item B")  # no range: must NOT be asked for an amount
    answers = ["p", "50", "999", "abc", "-3", "45", "c"]
    assert cli(path, "record", "--date", "2026-12-03", answers=answers) == 0
    entries = stored(path)["records"]["2026-12-03"]["entries"]
    assert entries[0]["amount"] == 45 and entries[0]["percent"] == 50
    assert entries[1]["amount"] is None
    out = capsys.readouterr().out
    assert "out of range" in out and "Invalid amount" in out


def test_amount_can_be_left_empty(path):
    cli(path, "add", "Item A", "--min", "0", "--max", "300")
    cli(path, "record", "--date", "2026-12-03", answers=["c", ""])
    assert stored(path)["records"]["2026-12-03"]["entries"][0]["amount"] is None


def test_skipped_items_are_not_asked_for_an_amount(path):
    cli(path, "add", "Item A", "--min", "0", "--max", "300")
    assert cli(path, "record", "--date", "2026-12-03", answers=["s"]) == 0   # no amount answer needed
    assert stored(path)["records"]["2026-12-03"]["entries"][0]["amount"] is None


def test_save_record_validates_amount_against_the_item_range(path):
    s = Store(path)
    s.add_item("Item A", 0, 100)
    s.add_item("Item B")
    with pytest.raises(AppError):
        s.save_record("2026-12-03", {1: ("completed", None, 101)})
    with pytest.raises(AppError):
        s.save_record("2026-12-03", {2: ("completed", None, 5)})   # Item B has no range
    s.save_record("2026-12-03", {1: ("completed", None, 100), 2: ("skipped", None, 5)})
    entries = s.records["2026-12-03"].entries
    assert entries[0].amount == 100 and entries[1].amount is None
    assert "2026-12-03" in s.records and len(s.records) == 1


def test_failed_record_changes_nothing(path):
    s = Store(path)
    s.add_item("Item A", 0, 100)
    s.save_record("2026-12-03", {1: ("completed", None, 10)})
    with pytest.raises(AppError):
        s.save_record("2026-12-03", {1: ("completed", None, 500)})
    assert Store(path).records["2026-12-03"].entries[0].amount == 10


def test_entry_amount_must_be_a_number():
    assert Entry(1, "x", "completed", 0, 12.5).amount == 12.5
    assert Entry(1, "x", "skipped", 0, 12.5).amount is None
    for bad in ("5", True, float("nan")):
        with pytest.raises(AppError):
            Entry(1, "x", "completed", 0, bad)


def test_summary_shows_the_amount_and_unit(path, capsys):
    cli(path, "add", "Item A", "--min", "0", "--max", "300", "--unit", "minutes")
    cli(path, "record", "--date", "2026-12-03", answers=["c", "45"])
    capsys.readouterr()
    cli(path, "summary", "--date", "2026-12-03")
    assert "amount: 45 minutes" in capsys.readouterr().out


def test_set_range_changes_and_clears_without_touching_history(path, capsys):
    cli(path, "add", "Item A", "--min", "0", "--max", "300")
    cli(path, "record", "--date", "2026-12-03", answers=["c", "250"])
    assert cli(path, "set-range", "1", "--min", "0", "--max", "100", "--unit", "minutes") == 0
    assert stored(path)["records"]["2026-12-03"]["entries"][0]["amount"] == 250  # old data untouched
    assert cli(path, "record", "--date", "2026-12-04", answers=["c", "500", "60"]) == 0
    assert cli(path, "set-range", "1", "--clear") == 0
    assert stored(path)["items"][0]["min_amount"] is None
    capsys.readouterr()
    assert cli(path, "set-range", "1", "--min", "9", "--max", "1") == 1
    assert cli(path, "set-range", "1") == 1
    assert cli(path, "set-range", "1", "--clear", "--min", "1") == 1


# ================================================================ Task 10 foundations

def test_old_week1_file_still_loads_and_works(path):
    path.write_text(json.dumps({
        "next_id": 3,
        "items": [{"id": 1, "name": "Item A"}, {"id": 2, "name": "Item B"}],
        "records": {"2026-12-01": {"date": "2026-12-01", "entries": [
            {"item_id": 1, "name": "Item A", "status": "completed", "percent": 100.0},
            {"item_id": 2, "name": "Item B", "status": "in_progress", "percent": 40.0}]}},
    }))
    s = Store(path)
    assert all(a.enabled for a in s.items)
    assert s.records["2026-12-01"].entries[0].amount is None
    assert cli(path, "record", "--date", "2026-12-02", answers=["c", "s"]) == 0
    assert cli(path, "rename", "1", "Item Z") == 0
    data = stored(path)
    assert data["version"] == SCHEMA_VERSION and data["next_id"] == 3
    assert data["records"]["2026-12-01"]["entries"][0]["name"] == "Item Z"


def test_empty_data_file_is_a_fresh_start(path):
    path.write_text("")
    assert Store(path).items == []
    assert cli(path, "add", "Item A") == 0


def test_save_leaves_no_temporary_files(path):
    s = Store(path)
    s.add_item("Item A")
    s.rename_item(1, "Item B")
    assert [f.name for f in path.parent.iterdir()] == ["d.json"]


def test_a_failed_save_does_not_damage_the_existing_file(path, monkeypatch):
    s = Store(path)
    s.add_item("Item A")
    before = path.read_text()

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr("common.os.replace", boom)
    with pytest.raises(OSError):
        s.add_item("Item B")
    assert path.read_text() == before
    assert [f.name for f in path.parent.iterdir()] == ["d.json"]  # temp file cleaned up


def test_ids_are_never_reused_across_runs(path):
    cli(path, "add", "Item A")
    cli(path, "add", "Item B")
    cli(path, "remove", "2")
    cli(path, "add", "Item C")
    assert [a["id"] for a in stored(path)["items"]] == [1, 3]


def test_recording_the_same_day_twice_does_not_duplicate(path):
    cli(path, "add", "Item A")
    for _ in range(5):
        cli(path, "record", "--date", "2026-12-03", answers=["p", "30"])
    data = stored(path)
    assert list(data["records"]) == ["2026-12-03"]
    assert len(data["records"]["2026-12-03"]["entries"]) == 1


def test_many_reruns_while_data_grows(path):
    """120 days of data, with renames, disabling and re-recording along the way."""
    for name in ("Item A", "Item B", "Item C"):
        cli(path, "add", name)
    cli(path, "set-range", "1", "--min", "0", "--max", "100", "--unit", "minutes")
    start = date(2026, 1, 1)
    for i in range(120):
        day = (start + timedelta(days=i)).isoformat()
        if i == 40:
            assert cli(path, "rename", "2", "Item B2") == 0
        if i == 60:
            assert cli(path, "disable", "3") == 0
        answers = ["c", "50", "p", "40", "s"] if i < 60 else ["c", "50", "p", "40"]
        assert cli(path, "record", "--date", day, answers=answers) == 0

    cli(path, "record", "--date", "2026-01-01", answers=["s", "s"])   # re-record an old day
    data = stored(path)
    assert len(data["records"]) == 120
    assert data["next_id"] == 4 and [a["id"] for a in data["items"]] == [1, 2, 3]
    for record in data["records"].values():
        ids = [e["item_id"] for e in record["entries"]]
        assert len(ids) == len(set(ids))                                   # no duplicate entries
        assert all(e["name"] == "Item B2" for e in record["entries"] if e["item_id"] == 2)
    assert len(data["records"]["2026-01-01"]["entries"]) == 3              # disabled item's entry kept
    assert len(data["records"]["2026-04-30"]["entries"]) == 2              # recorded after disabling
    assert [f.name for f in path.parent.iterdir()] == ["d.json"]


def test_data_survives_separate_program_runs(tmp_path):
    f = str(tmp_path / "d.json")

    def run(*args, stdin=""):
        return subprocess.run([sys.executable, APP, "--data-file", f, *args],
                              input=stdin, capture_output=True, text=True, cwd=tmp_path)

    assert run("add", "Item A", "--min", "0", "--max", "100").returncode == 0
    assert run("add", "Item B").returncode == 0
    assert run("record", "--date", "2026-12-03", stdin="c\n40\np\n60\n").returncode == 0
    assert run("rename", "1", "Item Z").returncode == 0
    assert run("disable", "2").returncode == 0
    out = run("summary", "--date", "2026-12-03").stdout
    assert "Item Z" in out and "amount: 40" in out and "Item B" in out
    assert "Item Z" in run("list").stdout