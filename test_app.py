import json
import pytest  # type: ignore[reportMissingImports]
from app import (Store, Entry, Record, AppError, parse_status,
                     parse_percent, parse_date, main)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "data.json")


def feed(answers):
    it = iter(answers)
    return lambda prompt="": next(it)



def test_parse_status_valid_and_shortcuts():
    assert parse_status("Completed") == "completed"
    assert parse_status("s") == "skipped"
    assert parse_status("in progress") == "in_progress"


def test_parse_status_invalid():
    with pytest.raises(AppError):
        parse_status("maybe")


@pytest.mark.parametrize("bad", ["-1", "101", "abc", ""])
def test_parse_percent_invalid(bad):
    with pytest.raises(AppError):
        parse_percent(bad)


def test_parse_percent_valid():
    assert parse_percent("50%") == 50
    assert parse_percent("0") == 0


def test_parse_date():
    assert parse_date("2026-12-03") == "2026-12-03"
    with pytest.raises(AppError):
        parse_date("03/12/2026")



def test_add_list_remove(store):
    a = store.add_item("  Item   A ")
    b = store.add_item("Item B")
    assert (a.id, a.name, b.id) == (1, "Item A", 2)
    store.remove_item(1)
    assert [x.name for x in store.items] == ["Item B"]
    assert store.add_item("Item D").id == 3


def test_duplicate_and_empty_names(store):
    store.add_item("Item B")
    with pytest.raises(AppError):
        store.add_item("item b")
    with pytest.raises(AppError):
        store.add_item("   ")


def test_remove_unknown(store):
    with pytest.raises(AppError):
        store.remove_item(99)


def test_entry_percent_rules():
    assert Entry(1, "x", "completed", 0).percent == 100
    assert Entry(1, "x", "skipped", 80).percent == 0
    assert Entry(1, "x", "in_progress", 40).percent == 40
    with pytest.raises(AppError):
        Entry(1, "x", "in_progress", 150)


def test_day_completion():
    c = Record("2026-12-03", [Entry(1, "a", "completed", 0),
                               Entry(2, "b", "skipped", 0),
                               Entry(3, "c", "in_progress", 50)])
    assert c.completion() == pytest.approx(50)
    assert Record("2026-12-03").completion() is None


def test_data_persists(tmp_path):
    path = tmp_path / "d.json"
    p = Store(path)
    p.add_item("Item B")
    p.save_record("2026-12-03", {1: ("in_progress", 30)})
    p2 = Store(path)
    assert p2.items[0].name == "Item B"
    assert p2.records["2026-12-03"].entries[0].percent == 30
    json.loads(path.read_text())


def test_corrupted_file(tmp_path):
    path = tmp_path / "d.json"
    path.write_text("{not json")
    with pytest.raises(AppError):
        Store(path)


def test_history_survives_item_removal(store):
    store.add_item("Item B")
    store.save_record("2026-12-03", {1: ("completed", None)})
    store.remove_item(1)
    assert store.records["2026-12-03"].entries[0].name == "Item B"


def test_weekly_stats(store):
    store.add_item("Item B")
    store.add_item("Item C")
    store.save_record("2026-11-30", {1: ("completed", None), 2: ("skipped", None)})  # Mon, 50
    store.save_record("2026-12-02", {1: ("completed", None), 2: ("completed", None)})  # Wed, 100
    store.save_record("2026-12-08", {1: ("skipped", None), 2: ("skipped", None)})  # next week
    s = store.weekly_stats("2026-12-03")
    assert s["recorded_days"] == 2
    assert s["average"] == pytest.approx(75)
    assert s["per_item"]["Item B"] == pytest.approx(100)
    assert s["per_item"]["Item C"] == pytest.approx(50)
    assert s["days"]["2026-12-01"] is None


def test_cli_flow(tmp_path, capsys):
    f = str(tmp_path / "d.json")
    assert main(["--data-file", f, "add", "Item", "A"]) == 0
    assert main(["--data-file", f, "add", "Item B"]) == 0
    assert main(["--data-file", f, "list"]) == 0
    answers = ["c", "maybe", "p", "abc", "60"]
    assert main(["--data-file", f, "record", "--date", "2026-12-03"],
                input_fn=feed(answers)) == 0

    capsys.readouterr()
    assert main(["--data-file", f, "summary", "--date", "2026-12-03"]) == 0
    out = capsys.readouterr().out
    assert "Overall: 80%" in out
    assert main(["--data-file", f, "week", "--date", "2026-12-03"]) == 0
    assert "Weekly average: 80%" in capsys.readouterr().out


def test_cli_errors(tmp_path, capsys):
    f = str(tmp_path / "d.json")
    assert main(["--data-file", f, "remove", "5"]) == 1
    assert main(["--data-file", f, "record"], input_fn=feed([])) == 1
    assert main(["--data-file", f, "summary", "--date", "2026-12-03"]) == 1
    assert "Error" in capsys.readouterr().err