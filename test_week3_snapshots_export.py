"""Week 3 tests: named snapshots (save / load / list / delete) and the export folder."""
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

import exporting
import snapshots
from app import AppError, Store, build_report, main
from common import write_text_atomic

APP = str(Path(__file__).resolve().parent / "app.py")


def D(day: int) -> str:
    return f"2025-12-{day:02d}"


@pytest.fixture
def path(tmp_path):
    return tmp_path / "d.json"


def cli(path, *args):
    return main(["--data-file", str(path), *args])


def stored(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sample(path):
    s = Store(path)
    s.add_item("Reading", 0, 300, "minutes", target=60)
    s.add_item("Running")
    s.add_item("Journal")
    s.save_record(D(1), {1: ("completed", None, 45), 2: ("in_progress", 50), 3: ("completed", None)}, note="Slow start")
    s.save_record(D(2), {1: ("in_progress", 60, 20), 2: ("completed", None), 3: ("skipped", None)})
    s.save_record(D(4), {1: ("completed", None, 90), 2: ("completed", None), 3: ("completed", None)}, note="Rest day")
    return s


def snap_dir(path):
    return path.with_name("d_snapshots")


# ================================================================ snapshots: names

@pytest.mark.parametrize("name", ["a", "before-cleanup", "Week_1", "2025", "x" * 40, "A-b_C-1"])
def test_valid_snapshot_names(name):
    assert snapshots.validate_name(name) == name
    assert snapshots.validate_name(f"  {name}  ") == name


@pytest.mark.parametrize("name", ["", "   ", "a b", "a/b", "a\\b", "a.json", "../x", "-start", "_start", "x" * 41,
                                  "name!", "naïve", "tab\tname", "con", "NUL", "Com1", "lpt9", "aux"])
def test_invalid_snapshot_names(name):
    with pytest.raises(AppError):
        snapshots.validate_name(name)


# ================================================================ snapshots: save, list, load, delete

def test_save_and_list(path, capsys):
    sample(path)
    assert cli(path, "snapshot", "list") == 0
    assert "No snapshots yet" in capsys.readouterr().out
    assert cli(path, "snapshot", "save", "first") == 0
    assert "Snapshot 'first' saved (3 items, 3 days)." in capsys.readouterr().out
    assert cli(path, "snapshot", "save", "second") == 0
    capsys.readouterr()
    assert cli(path, "snapshot", "list") == 0
    out = capsys.readouterr().out
    assert "first" in out and "second" in out and "Items" in out
    row = next(line for line in out.splitlines() if line.startswith("first"))
    assert row.split()[-2:] == ["3", "3"]
    assert sorted(f.name for f in snap_dir(path).iterdir()) == ["first.json", "second.json"]


def test_the_snapshot_file_has_the_data_and_a_timestamp(path):
    s = sample(path)
    snapshots.save_snapshot(snap_dir(path), "x", s.to_raw(), now=datetime(2025, 12, 5, 10, 30, 15))
    content = json.loads((snap_dir(path) / "x.json").read_text(encoding="utf-8"))
    assert content["name"] == "x" and content["saved_at"] == "2025-12-05T10:30:15"
    assert content["data"] == stored(path)


def test_save_refuses_to_replace_a_snapshot_unless_told_to(path, capsys):
    s = sample(path)
    cli(path, "snapshot", "save", "keep")
    capsys.readouterr()
    s.add_item("Extra")
    assert cli(path, "snapshot", "save", "keep") == 1
    assert "already exists" in capsys.readouterr().err
    assert len(snapshots.read_snapshot(snap_dir(path), "keep")["data"]["items"]) == 3
    assert cli(path, "snapshot", "save", "keep", "--overwrite") == 0
    assert len(snapshots.read_snapshot(snap_dir(path), "keep")["data"]["items"]) == 4


def test_names_are_not_case_sensitive(path, capsys):
    sample(path)
    cli(path, "snapshot", "save", "Before")
    capsys.readouterr()
    assert cli(path, "snapshot", "save", "before") == 1
    assert cli(path, "snapshot", "load", "BEFORE") == 0
    assert [f.name for f in snap_dir(path).iterdir() if f.name != "autosave-before-load.json"] == ["before.json"]


def test_bad_names_are_rejected_by_the_command(path, capsys):
    sample(path)
    for name in ("bad name", "a/b", "con", "x" * 41):
        assert cli(path, "snapshot", "save", name) == 1
        assert "Error" in capsys.readouterr().err
    assert not snap_dir(path).exists()


def test_load_brings_back_the_saved_state_completely(path, capsys):
    s = sample(path)
    cli(path, "snapshot", "save", "good-state")
    s = Store(path)
    s.rename_item(1, "Study")
    s.remove_item(3)
    s.add_item("Late addition")
    s.save_record(D(9), {1: ("completed", None, 10)})
    s.save_record(D(1), {1: ("skipped", None)})
    capsys.readouterr()
    assert cli(path, "snapshot", "load", "good-state") == 0
    out = capsys.readouterr().out
    assert "Snapshot 'good-state' loaded (3 items, 3 days)." in out
    assert "saved as the snapshot 'autosave-before-load'" in out
    after = Store(path)
    assert [i.name for i in after.items] == ["Reading", "Running", "Journal"]
    assert sorted(after.records) == [D(1), D(2), D(4)]
    assert after.records[D(1)].entries[0].status == "completed" and after.records[D(1)].note == "Slow start"
    assert after.items[0].target == 60 and after.next_id == 4


def test_a_load_can_be_undone_with_the_automatic_copy(path, capsys):
    sample(path)
    cli(path, "snapshot", "save", "old")
    s = Store(path)
    s.add_item("Work done after the snapshot")
    before_load = stored(path)
    cli(path, "snapshot", "load", "old")
    assert "Work done after the snapshot" not in path.read_text(encoding="utf-8")
    assert cli(path, "snapshot", "load", "autosave-before-load") == 0
    assert stored(path) == before_load


def test_loading_into_empty_data_makes_no_automatic_copy(path, capsys):
    sample(path)
    cli(path, "snapshot", "save", "full")
    path.unlink()
    capsys.readouterr()
    assert cli(path, "snapshot", "load", "full") == 0
    assert "previous data" not in capsys.readouterr().out
    assert not (snap_dir(path) / "autosave-before-load.json").exists()
    assert len(Store(path).items) == 3


def test_every_load_replaces_the_previous_automatic_copy(path):
    s = sample(path)
    cli(path, "snapshot", "save", "base")
    Store(path).add_item("One")
    cli(path, "snapshot", "load", "base")
    Store(path).add_item("Two")
    cli(path, "snapshot", "load", "base")
    auto = snapshots.read_snapshot(snap_dir(path), snapshots.AUTOSAVE_NAME)["data"]
    assert [i["name"] for i in auto["items"]][-1] == "Two"


def test_a_snapshot_is_not_changed_by_later_work(path):
    s = sample(path)
    cli(path, "snapshot", "save", "frozen")
    s.add_item("Later")
    s.save_record(D(7), {1: ("completed", None, 1)})
    data = snapshots.read_snapshot(snap_dir(path), "frozen")["data"]
    assert len(data["items"]) == 3 and D(7) not in data["records"]


def test_several_snapshots_live_side_by_side(path):
    s = sample(path)
    for n in range(12):
        Store(path).add_item(f"Item {n}")
        assert cli(path, "snapshot", "save", f"state-{n:02d}") == 0
    rows = snapshots.list_snapshots(snap_dir(path))
    assert len(rows) == 12 and [r["items"] for r in rows] == list(range(4, 16))
    cli(path, "snapshot", "load", "state-03")
    assert len(Store(path).items) == 7


def test_delete(path, capsys):
    sample(path)
    cli(path, "snapshot", "save", "gone")
    capsys.readouterr()
    assert cli(path, "snapshot", "delete", "gone") == 0
    assert "deleted" in capsys.readouterr().out
    assert cli(path, "snapshot", "delete", "gone") == 1
    assert "No snapshot named 'gone'" in capsys.readouterr().err
    assert cli(path, "snapshot", "load", "gone") == 1


def test_loading_a_missing_snapshot_changes_nothing(path, capsys):
    sample(path)
    before = path.read_bytes()
    assert cli(path, "snapshot", "load", "nothing-here") == 1
    assert "snapshot list" in capsys.readouterr().err
    assert path.read_bytes() == before


def test_a_corrupted_snapshot_is_refused_without_side_effects(path, capsys):
    sample(path)
    snap_dir(path).mkdir()
    (snap_dir(path) / "broken.json").write_text("{not json")
    (snap_dir(path) / "wrong-shape.json").write_text('{"data": []}')
    (snap_dir(path) / "no-data.json").write_text('{"name": "x"}')
    before = path.read_bytes()
    for name in ("broken", "wrong-shape", "no-data"):
        assert cli(path, "snapshot", "load", name) == 1
        assert "corrupted" in capsys.readouterr().err
    assert path.read_bytes() == before
    assert not (snap_dir(path) / "autosave-before-load.json").exists()


def test_a_snapshot_with_invalid_data_is_refused_without_side_effects(path, capsys):
    sample(path)
    bad = {"next_id": 2, "items": [{"id": 1, "name": "x"}], "records": {
        D(1): {"date": D(1), "entries": [{"item_id": 1, "name": "x", "status": "bogus", "percent": 0}]}}}
    snapshots.save_snapshot(snap_dir(path), "invalid", bad)
    before = path.read_bytes()
    assert cli(path, "snapshot", "load", "invalid") == 1
    assert "Error" in capsys.readouterr().err
    assert path.read_bytes() == before
    assert not (snap_dir(path) / "autosave-before-load.json").exists()
    assert [f.name for f in path.parent.iterdir() if f.suffix == ".tmp"] == []


def test_list_shows_unreadable_files(path, capsys):
    sample(path)
    cli(path, "snapshot", "save", "fine")
    (snap_dir(path) / "junk.json").write_text("garbage")
    capsys.readouterr()
    assert cli(path, "snapshot", "list") == 0
    out = capsys.readouterr().out
    assert "fine" in out and "junk" in out and "unreadable" in out


def test_snapshot_folder_option_and_default_location(path, tmp_path):
    sample(path)
    assert snapshots.default_directory(path) == tmp_path / "d_snapshots"
    other = tmp_path / "elsewhere"
    assert main(["--data-file", str(path), "--snapshot-dir", str(other), "snapshot", "save", "x"]) == 0
    assert (other / "x.json").exists() and not snap_dir(path).exists()


def test_settings_are_not_part_of_a_snapshot(path):
    sample(path)
    cli(path, "config", "set", "range_days", "30")
    cli(path, "snapshot", "save", "s")
    cli(path, "config", "set", "range_days", "5")
    cli(path, "snapshot", "load", "s")
    assert Store(path).get_config()["range_days"] == 5


def test_saving_leaves_no_temporary_files(path):
    sample(path)
    cli(path, "snapshot", "save", "s")
    cli(path, "snapshot", "load", "s")
    assert [f.name for f in snap_dir(path).iterdir() if f.suffix == ".tmp"] == []
    assert [f.name for f in path.parent.iterdir() if f.suffix == ".tmp"] == []


def test_snapshots_work_across_separate_program_runs(tmp_path):
    f = str(tmp_path / "d.json")

    def run(*args):
        return subprocess.run([sys.executable, APP, "--data-file", f, *args], capture_output=True, text=True, cwd=tmp_path)

    assert run("add", "Item A").returncode == 0
    assert run("snapshot", "save", "one").returncode == 0
    assert run("add", "Item B").returncode == 0
    assert run("snapshot", "save", "two").returncode == 0
    assert "Item B" in run("list").stdout
    assert run("snapshot", "load", "one").returncode == 0
    listing = run("list").stdout
    assert "Item A" in listing and "Item B" not in listing
    assert run("snapshot", "load", "two").returncode == 0
    assert "Item B" in run("list").stdout
    names = run("snapshot", "list").stdout
    assert "one" in names and "two" in names and "autosave-before-load" in names


def test_replace_with_raw_keeps_the_object_in_sync(path):
    s = sample(path)
    other = Store(path.with_name("other.json"))
    other.add_item("Only item")
    s.replace_with_raw(other.to_raw())
    assert [i.name for i in s.items] == ["Only item"] and s.records == {}
    assert [i.name for i in Store(path).items] == ["Only item"]


# ================================================================ export: slicing the raw data

def test_slice_raw_range_is_inclusive(path):
    raw = sample(path).to_raw()
    part = exporting.slice_raw(raw, D(2), D(4))
    assert list(part["records"]) == [D(2), D(4)]
    assert exporting.slice_raw(raw, D(3), D(3))["records"] == {}
    assert list(exporting.slice_raw(raw, D(1), D(31))["records"]) == [D(1), D(2), D(4)]
    assert part["slice"] == {"from": D(2), "to": D(4), "filtered": False}
    assert part["next_id"] == raw["next_id"] and len(part["items"]) == 3


def test_slice_raw_with_a_filter_drops_items_entries_and_empty_days(path):
    raw = sample(path).to_raw()
    part = exporting.slice_raw(raw, D(1), D(31), lambda item_id: item_id == 1)
    assert [i["id"] for i in part["items"]] == [1]
    assert all([e["item_id"] for e in r["entries"]] == [1] for r in part["records"].values())
    assert part["slice"]["filtered"] is True
    gone = exporting.slice_raw(raw, D(1), D(31), lambda item_id: False)
    assert gone["records"] == {} and gone["items"] == []


def test_slice_raw_does_not_change_the_original(path):
    raw = sample(path).to_raw()
    snapshot = json.dumps(raw, sort_keys=True)
    exporting.slice_raw(raw, D(2), D(2), lambda item_id: item_id == 2)
    assert json.dumps(raw, sort_keys=True) == snapshot


def test_a_slice_is_a_normal_data_file(path, tmp_path):
    raw = sample(path).to_raw()
    target = tmp_path / "slice.json"
    target.write_text(json.dumps(exporting.slice_raw(raw, D(1), D(2))), encoding="utf-8")
    loaded = Store(target)
    assert sorted(loaded.records) == [D(1), D(2)] and loaded.records[D(1)].note == "Slow start"
    assert loaded.items[0].target == 60 and loaded.next_id == 4


# ================================================================ export: the folder

def run_export(path, folder, *args):
    return cli(path, "export", "--from", D(1), "--to", D(5), "--out", str(folder), *args)


def test_export_creates_one_folder_with_four_files(path, tmp_path, capsys):
    sample(path)
    folder = tmp_path / "out"
    assert run_export(path, folder) == 0
    out = capsys.readouterr().out
    assert "saved in" in out and "3 days, 9 entries, 3 items" in out
    assert sorted(f.name for f in folder.iterdir()) == sorted(exporting.EXPORT_FILES)


def test_export_contents_match_the_report_and_the_data(path, tmp_path):
    s = sample(path)
    folder = tmp_path / "out"
    run_export(path, folder)
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    expected = build_report(s, D(1), D(5))
    assert {k: v for k, v in report.items() if k != "generated_on"} == {k: v for k, v in expected.items() if k != "generated_on"}
    sliced = json.loads((folder / "data_slice.json").read_text(encoding="utf-8"))
    assert sliced["records"] == s.to_raw()["records"]
    assert report["overall"]["average_completion"] == 78.89


def test_export_manifest_describes_the_files_exactly(path, tmp_path):
    sample(path)
    folder = tmp_path / "out"
    run_export(path, folder)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["export_version"] == 1
    assert manifest["range"]["from"] == D(1) and manifest["counts"] == {"items": 3, "days": 3, "entries": 9}
    assert sorted(manifest["files"]) == ["data_slice.json", "report.json", "summary.txt"]
    for name, info in manifest["files"].items():
        data = (folder / name).read_bytes()
        assert info["bytes"] == len(data) and info["sha256"] == hashlib.sha256(data).hexdigest()


def test_export_summary_text(path, tmp_path):
    sample(path)
    folder = tmp_path / "out"
    run_export(path, folder)
    text = (folder / "summary.txt").read_text(encoding="utf-8")
    assert "Range: 2025-12-01 to 2025-12-05 (5 days, 3 with a record)" in text
    assert "Overall average completion: 78.9%" in text
    assert "Best day:  2025-12-04 (100.0%)" in text and "Worst day: 2025-12-02 (53.3%)" in text
    assert "Reading (enabled): average 86.7%" in text and "amount total 155 minutes (average 51.67)" in text
    assert "2025-12-01  completion 83.3%  note: Slow start" in text
    assert "2025-12-02  completion 53.3%\n" in text


def test_export_refuses_a_folder_that_already_has_files(path, tmp_path, capsys):
    sample(path)
    folder = tmp_path / "out"
    folder.mkdir()
    (folder / "mine.txt").write_text("precious")
    assert run_export(path, folder) == 1
    assert "already has files" in capsys.readouterr().err
    assert [f.name for f in folder.iterdir()] == ["mine.txt"]


def test_export_into_an_existing_empty_folder_is_fine(path, tmp_path):
    sample(path)
    folder = tmp_path / "empty"
    folder.mkdir()
    assert run_export(path, folder) == 0
    assert (folder / "manifest.json").exists()


def test_export_overwrite_replaces_only_its_own_files(path, tmp_path):
    s = sample(path)
    folder = tmp_path / "out"
    run_export(path, folder)
    (folder / "mine.txt").write_text("precious")
    (folder / "report.json").write_text("old")
    s.save_record(D(5), {1: ("completed", None, 10), 2: ("completed", None), 3: ("completed", None)})
    assert run_export(path, folder, "--overwrite") == 0
    assert (folder / "mine.txt").read_text() == "precious"
    assert json.loads((folder / "report.json").read_text())["range"]["recorded_days"] == 4
    assert json.loads((folder / "manifest.json").read_text())["counts"]["days"] == 4


def test_export_to_a_path_that_is_a_file(path, tmp_path, capsys):
    sample(path)
    target = tmp_path / "afile"
    target.write_text("x")
    assert run_export(path, target) == 1
    assert "is a file" in capsys.readouterr().err
    assert target.read_text() == "x"


def test_export_can_never_replace_the_data_file(tmp_path, capsys):
    data = tmp_path / "report.json"
    sample(data)
    before = data.read_bytes()
    assert cli(data, "export", "--from", D(1), "--to", D(5), "--out", str(tmp_path), "--overwrite") == 1
    assert "data or config file" in capsys.readouterr().err
    assert data.read_bytes() == before


def test_export_with_filters(path, tmp_path):
    sample(path)
    folder = tmp_path / "out"
    assert run_export(path, folder, "--items", "1", "3") == 0
    sliced = json.loads((folder / "data_slice.json").read_text(encoding="utf-8"))
    assert [i["id"] for i in sliced["items"]] == [1, 3]
    assert all(e["item_id"] in (1, 3) for r in sliced["records"].values() for e in r["entries"])
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    assert report["filters"] == {"items": [1, 3], "enabled_only": False}
    assert "Filter: items 1, 3" in (folder / "summary.txt").read_text(encoding="utf-8")
    assert json.loads((folder / "manifest.json").read_text())["counts"] == {"items": 2, "days": 3, "entries": 6}


def test_export_enabled_only(path, tmp_path):
    s = sample(path)
    s.set_enabled(2, False)
    folder = tmp_path / "out"
    assert run_export(path, folder, "--enabled-only") == 0
    assert [i["id"] for i in json.loads((folder / "data_slice.json").read_text())["items"]] == [1, 3]


def test_export_of_an_empty_range_still_makes_a_valid_folder(path, tmp_path):
    sample(path)
    folder = tmp_path / "out"
    assert cli(path, "export", "--from", "2025-06-01", "--to", "2025-06-07", "--out", str(folder)) == 0
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["counts"]["days"] == 0
    assert "no data in this range" in (folder / "summary.txt").read_text(encoding="utf-8")
    assert "(no recorded days)" in (folder / "summary.txt").read_text(encoding="utf-8")


def test_export_default_folder_name_and_range(path, tmp_path, monkeypatch):
    sample(path)
    monkeypatch.chdir(tmp_path)
    assert cli(path, "export", "--from", D(1), "--to", D(5)) == 0
    assert (tmp_path / "export_2025-12-01_2025-12-05" / "manifest.json").exists()


def test_export_uses_the_default_range_length_from_the_settings(path, tmp_path, monkeypatch):
    sample(path)
    cli(path, "config", "set", "range_days", "3")
    folder = tmp_path / "out"
    assert cli(path, "export", "--to", D(5), "--out", str(folder)) == 0
    assert json.loads((folder / "manifest.json").read_text())["range"] == {
        "from": D(3), "to": D(5), "days": 3, "recorded_days": 1}   # only 12-04 is recorded


@pytest.mark.parametrize("args", [["--from", D(5), "--to", D(1)], ["--from", "nonsense"], ["--items", "88"]])
def test_export_bad_input_creates_nothing(path, tmp_path, args, capsys):
    sample(path)
    folder = tmp_path / "out"
    assert cli(path, "export", *args, "--out", str(folder)) == 1
    assert "Error" in capsys.readouterr().err
    assert not folder.exists()


def test_exporting_again_gives_the_same_data(path, tmp_path):
    sample(path)
    folder = tmp_path / "out"
    run_export(path, folder)
    first = {n: (folder / n).read_bytes() for n in ("data_slice.json", "summary.txt")}
    run_export(path, folder, "--overwrite")
    assert {n: (folder / n).read_bytes() for n in ("data_slice.json", "summary.txt")} == first
    assert [f.name for f in folder.iterdir() if f.suffix == ".tmp"] == []


def test_export_keeps_non_english_text_readable(path, tmp_path):
    s = Store(path)
    s.add_item("Ընթերցանություն")
    s.save_record(D(1), {1: ("completed", None)}, note="Լավ օր")
    folder = tmp_path / "out"
    assert run_export(path, folder) == 0
    for name in ("data_slice.json", "report.json", "summary.txt"):
        assert "Ընթերցանություն" in (folder / name).read_text(encoding="utf-8")
    assert Store(folder / "data_slice.json").records[D(1)].note == "Լավ օր"


@pytest.mark.skipif(os.name == "nt", reason="file permissions work differently on Windows")
def test_exported_and_saved_files_get_normal_permissions(path, tmp_path):
    sample(path)
    folder = tmp_path / "out"
    run_export(path, folder)
    mask = os.umask(0)
    os.umask(mask)
    expected = 0o666 & ~mask
    for file in list(folder.iterdir()) + [path]:
        assert file.stat().st_mode & 0o777 == expected, file.name


def test_write_text_atomic_writes_the_bytes_exactly(tmp_path):
    target = tmp_path / "x.txt"
    assert write_text_atomic(target, "a\nb\r\nՀ") == "a\nb\r\nՀ".encode("utf-8")
    assert target.read_bytes() == "a\nb\r\nՀ".encode("utf-8")