"""Week 3 tests for the interface (task 8).

Part 1 tests ui_controller.Controller: everything the window does, with no window.
Part 2 opens the real window (gui.TrackerWindow) and uses it like a person would:
it fills the boxes, presses the buttons and reads what is shown. Those tests are skipped
automatically when Python has no tkinter or there is no screen. The window is hidden
while the tests run, and the pop-ups are replaced so nothing waits for a click.
"""
import json
import sys
from pathlib import Path

import pytest

from app import AppError, Store, main
from ui_controller import Controller


def D(day: int) -> str:
    return f"2025-12-{day:02d}"


@pytest.fixture
def ctl(tmp_path):
    return Controller(tmp_path / "d.json")


def stored(controller):
    return json.loads(Path(controller.data_file).read_text(encoding="utf-8"))


def two_items(ctl):
    ctl.add_item("Reading", "0", "300", "minutes", "60")
    ctl.add_item("Stretching")


def row(item_id, status="completed", percent="", amount=""):
    return {"item_id": item_id, "status": status, "percent": percent, "amount": amount}


# ================================================================ part 1: the logic behind the window

def test_adding_items_from_text_boxes(ctl):
    assert ctl.add_item("Reading", "0", "300", "minutes", "60") == "Added item #1: Reading"
    assert ctl.add_item("  Stretching ") == "Added item #2: Stretching"
    assert ctl.item_rows() == [(1, "Reading", "enabled", "0-300 minutes", "60 minutes"),
                               (2, "Stretching", "enabled", "-", "-")]


@pytest.mark.parametrize("args,message", [
    (("X", "abc", "10", "", ""), "The minimum must be a number."),
    (("X", "0", "nan", "", ""), "The maximum must be a number."),
    (("X", "0", "10", "", "x"), "The target must be a number."),
    (("X", "5", "1", "", ""), "greater than maximum"),
    (("X", "0", "", "", ""), "both a minimum and a maximum"),
    (("X", "0", "10", "", "50"), "outside the allowed amount range"),
    (("X", "", "", "", "150"), "percent"),
    (("   ", "", "", "", ""), "cannot be empty"),
])
def test_bad_item_input_is_reported_and_nothing_is_added(ctl, args, message):
    with pytest.raises(AppError, match=message):
        ctl.add_item(*args)
    assert ctl.item_rows() == []


def test_duplicate_item_names_are_refused(ctl):
    ctl.add_item("Reading")
    with pytest.raises(AppError, match="already exists"):
        ctl.add_item("reading")


def test_item_details_are_text_for_the_edit_boxes(ctl):
    two_items(ctl)
    assert ctl.item_details(1) == {"name": "Reading", "min": "0", "max": "300", "unit": "minutes",
                                   "target": "60", "enabled": True}
    assert ctl.item_details(2) == {"name": "Stretching", "min": "", "max": "", "unit": "", "target": "",
                                   "enabled": True}
    with pytest.raises(AppError):
        ctl.item_details(9)


def test_rename_toggle_range_target_and_remove(ctl):
    two_items(ctl)
    assert ctl.rename_item(2, "Yoga") == "Renamed Stretching -> Yoga (0 history entries updated)"
    assert ctl.toggle_item(2) == "Disabled Yoga"
    assert ctl.item_rows()[1][2] == "disabled"
    assert ctl.toggle_item(2) == "Enabled Yoga"
    assert ctl.set_target(2, "80") == "Yoga: daily target 80"
    assert ctl.set_target(2, "") == "Target removed"
    assert ctl.set_target(2, "") == "That item has no target"
    assert ctl.set_range(2, "0", "20", "km") == "Yoga: amount range 0-20 km"
    assert ctl.set_range(2, "", "", "") == "Yoga no longer records an amount"
    assert ctl.remove_item(2) == "Removed Yoga (its history is kept)"
    assert [r[1] for r in ctl.item_rows()] == ["Reading"]


def test_range_boxes_need_both_limits(ctl):
    two_items(ctl)
    with pytest.raises(AppError, match="both the minimum and the maximum"):
        ctl.set_range(2, "5", "", "")
    with pytest.raises(AppError, match="would be outside the new range"):
        ctl.set_range(1, "0", "30", "")          # the target 60 would no longer fit


def test_errors_on_unknown_items(ctl):
    for action in (lambda: ctl.rename_item(9, "x"), lambda: ctl.toggle_item(9), lambda: ctl.set_target(9, "5"),
                   lambda: ctl.remove_item(9), lambda: ctl.set_range(9, "0", "1", "")):
        with pytest.raises(AppError, match="No item with id 9"):
            action()


def test_the_controller_always_shows_what_is_really_in_the_file(ctl):
    two_items(ctl)
    Store(ctl.data_file).add_item("Added elsewhere")           # another program changed the file
    assert [r[1] for r in ctl.item_rows()] == ["Reading", "Stretching", "Added elsewhere"]


# ---------------------------------------------------------------- the record form

def test_record_form_for_a_new_day(ctl):
    two_items(ctl)
    form = ctl.record_form(D(5))
    assert form["day"] == D(5) and form["exists"] is False and form["note"] == ""
    assert form["rows"] == [
        {"item_id": 1, "name": "Reading", "status": "completed", "percent": "", "amount": "",
         "tracks_amount": True, "hint": "0-300 minutes"},
        {"item_id": 2, "name": "Stretching", "status": "completed", "percent": "", "amount": "",
         "tracks_amount": False, "hint": ""}]


def test_record_form_is_filled_in_from_an_existing_day(ctl):
    two_items(ctl)
    ctl.save_record(D(5), [row(1, "in_progress", "40", "25"), row(2, "skipped")], "a note")
    form = ctl.record_form(D(5))
    assert form["exists"] is True and form["note"] == "a note"
    assert (form["rows"][0]["status"], form["rows"][0]["percent"], form["rows"][0]["amount"]) == ("in_progress", "40", "25")
    assert form["rows"][1]["status"] == "skipped"


def test_record_form_leaves_out_disabled_items_and_rejects_bad_dates(ctl):
    two_items(ctl)
    ctl.toggle_item(1)
    assert [r["name"] for r in ctl.record_form(D(5))["rows"]] == ["Stretching"]
    for bad in ("", "nonsense", "2025-02-30"):
        with pytest.raises(AppError):
            ctl.record_form(bad)


def test_saving_a_day(ctl):
    two_items(ctl)
    message = ctl.save_record(D(5), [row(1, "completed", amount="45"), row(2, "in_progress", "50")], "Good day")
    assert message == "Saved the record for 2025-12-05. Completion: 75%"
    data = stored(ctl)["records"][D(5)]
    assert data["note"] == "Good day"
    assert [(e["status"], e["percent"], e["amount"]) for e in data["entries"]] == [("completed", 100.0, 45), ("in_progress", 50.0, None)]
    assert ctl.save_record(D(5), [row(1, "skipped"), row(2, "skipped")], "Good day").startswith("Updated the record")


def test_the_note_can_be_changed_and_removed(ctl):
    two_items(ctl)
    ctl.save_record(D(5), [row(1, amount="1"), row(2)], "first")
    ctl.save_record(D(5), [row(1, amount="1"), row(2)], "  second   note ")
    assert stored(ctl)["records"][D(5)]["note"] == "second note"
    ctl.save_record(D(5), [row(1, amount="1"), row(2)], "")
    assert stored(ctl)["records"][D(5)]["note"] == ""


def test_a_day_with_a_bad_entry_saves_nothing_and_lists_every_problem(ctl):
    two_items(ctl)
    with pytest.raises(AppError) as error:
        ctl.save_record(D(5), [row(1, "completed", amount="999"), row(2, "in_progress", "abc")], "note")
    text = str(error.value)
    assert text.startswith("Nothing was saved:")
    assert "Reading: Amount 999 is out of range (0-300)" in text and "Stretching: Invalid percentage 'abc'" in text
    assert D(5) not in stored(ctl)["records"]


@pytest.mark.parametrize("bad_row,message", [
    (row(1, "completed", amount="abc"), "Invalid amount"),
    (row(1, "completed", amount="-1"), "out of range"),
    (row(1, "in_progress", ""), "Invalid percentage"),
    (row(1, "in_progress", "101", "5"), "out of range"),
    (row(1, "bogus"), "Invalid status"),
])
def test_invalid_rows(ctl, bad_row, message):
    two_items(ctl)
    with pytest.raises(AppError, match=message):
        ctl.save_record(D(5), [bad_row], "")


def test_an_empty_amount_is_allowed_and_a_skipped_amount_is_ignored(ctl):
    two_items(ctl)
    ctl.save_record(D(5), [row(1, "completed", amount=""), row(2, "skipped")], "")
    ctl.save_record(D(6), [row(1, "skipped", amount="999"), row(2, "completed", amount="ignored")], "")
    entries = stored(ctl)["records"]
    assert entries[D(5)]["entries"][0]["amount"] is None
    assert entries[D(6)]["entries"][0]["amount"] is None and entries[D(6)]["entries"][1]["amount"] is None


def test_saving_needs_enabled_items(ctl):
    with pytest.raises(AppError, match="no enabled items"):
        ctl.save_record(D(5), [], "")
    two_items(ctl)
    with pytest.raises(AppError, match="not an enabled item"):
        ctl.save_record(D(5), [row(7)], "")
    ctl.toggle_item(1)
    with pytest.raises(AppError, match="not an enabled item"):
        ctl.save_record(D(5), [row(1)], "")


def test_recording_a_day_again_keeps_the_entry_of_a_disabled_item(ctl):
    two_items(ctl)
    ctl.save_record(D(5), [row(1, amount="45"), row(2)], "")
    ctl.toggle_item(1)
    ctl.save_record(D(5), [row(2, "skipped")], "")
    assert [e["item_id"] for e in stored(ctl)["records"][D(5)]["entries"]] == [1, 2]


# ---------------------------------------------------------------- summaries: the same text as the command line

def filled(ctl):
    ctl.add_item("Reading", "0", "300", "minutes", "60")
    ctl.add_item("Running", "0", "20", "km")
    ctl.add_item("Stretching")
    for day, rows in {1: ("completed", "in_progress", "completed"), 2: ("in_progress", "completed", "skipped"),
                      4: ("completed", "completed", "completed"), 5: ("completed", "skipped", "in_progress")}.items():
        ctl.save_record(D(day), [row(1, rows[0], "50", "30"), row(2, rows[1], "40", "4"),
                                 row(3, rows[2], "60")], "note " + str(day))
    return ctl


def test_the_run_method_returns_the_exit_code_and_the_printed_text(ctl):
    filled(ctl)
    code, text = ctl.run("summary", "--date", D(4))
    assert code == 0 and text.startswith("Daily summary - 2025-12-04") and "Overall: 100%" in text
    code, text = ctl.run("summary", "--date", D(20))
    assert code == 1 and "Nothing recorded for 2025-12-20" in text
    code, text = ctl.run("nonsense")
    assert code == 2 and "usage" in text.lower()


def test_every_view(ctl):
    filled(ctl)
    assert "Daily summary - 2025-12-05" in ctl.view("summary", D(5))
    assert "Daily recap - 2025-12-05" in ctl.view("recap", D(5)) and "Note: note 5" in ctl.view("recap", D(5))
    assert "Weekly summary - 2025-12-01 to 2025-12-07" in ctl.view("week", D(5))
    table = ctl.view("table", D(5), "3")
    assert "last 3 days up to 2025-12-05" in table and "2025-12-03" in table and "2025-12-04" in table
    assert "2025-12-02" not in table                                      # only 3 days: the 3rd, 4th and 5th
    assert "Trends up to 2025-12-05" in ctl.view("trend", D(5))
    assert "How each decision was made" in ctl.view("trend", D(5), explain=True)
    missing = ctl.view("missing", D(5), "5")
    assert "2025-12-01 to 2025-12-05 (5 days)" in missing and "2025-12-03" in missing
    assert ctl.view("compare", D(5), "7").startswith("Comparison of two ranges")


def test_views_show_the_targets(ctl):
    filled(ctl)
    assert "target: 30/60 minutes - 50%" in ctl.view("summary", D(5))
    assert "Targets (daily target" in ctl.view("week", D(5))


def test_the_enabled_only_box(ctl):
    filled(ctl)
    ctl.toggle_item(2)
    assert "Running" in ctl.view("summary", D(5))
    assert "Running" not in ctl.view("summary", D(5), enabled_only=True)
    assert "Running" not in ctl.view("table", D(5), "3", enabled_only=True)


def test_view_errors_become_readable_messages(ctl):
    filled(ctl)
    with pytest.raises(AppError, match="Nothing recorded for 2025-12-20"):
        ctl.view("summary", D(20))
    with pytest.raises(AppError, match="Invalid date"):
        ctl.view("summary", "nonsense")
    for days in ("abc", "0", "-3", "1.5"):
        with pytest.raises(AppError, match="days"):
            ctl.view("table", D(5), days)
    with pytest.raises(AppError, match="Unknown view"):
        ctl.view("nothing", D(5))
    for text in ("", "   "):                          # no date typed = today, which has no record
        with pytest.raises(AppError, match="Nothing recorded"):
            ctl.view("summary", text)


def test_the_controller_passes_the_settings_and_snapshot_folders_on(tmp_path):
    ctl = Controller(tmp_path / "d.json", tmp_path / "my_settings.json", tmp_path / "snaps")
    ctl.add_item("Reading")
    code, text = ctl.run("config", "set", "range_days", "3")
    assert code == 0 and (tmp_path / "my_settings.json").exists()
    assert ctl.run("snapshot", "save", "one")[0] == 0 and (tmp_path / "snaps" / "one.json").exists()
    assert Store(tmp_path / "d.json", tmp_path / "my_settings.json").get_config()["range_days"] == 3


def test_everything_the_window_saves_can_be_read_by_the_command_line(ctl, capsys):
    two_items(ctl)
    ctl.save_record(D(5), [row(1, "in_progress", "40", "25"), row(2, "completed")], "from the window")
    assert main(["--data-file", str(ctl.data_file), "recap", "--date", D(5)]) == 0
    out = capsys.readouterr().out
    assert "Reading" in out and "amount: 25 minutes" in out and "Note: from the window" in out


# ================================================================ part 2: the real window

@pytest.fixture
def window(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    gui = pytest.importorskip("gui")
    try:
        win = gui.TrackerWindow(Controller(tmp_path / "d.json"))
    except tk.TclError as exc:
        pytest.skip(f"no screen available: {exc}")
    win.withdraw()
    win.errors = []
    win.confirm_answer = True
    # replace only the pop-up windows themselves, so the window's own error code is really used
    monkeypatch.setattr(gui.messagebox, "showerror", lambda title, text, **options: win.errors.append(text))
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda title, question, **options: win.confirm_answer)
    yield win
    win.destroy()


def fill_form(win, name="", low="", high="", unit="", target=""):
    tab = win.items_tab
    for var, value in ((tab.name_var, name), (tab.min_var, low), (tab.max_var, high),
                       (tab.unit_var, unit), (tab.target_var, target)):
        var.set(value)


def select(win, item_id):
    win.items_tab.tree.selection_set(str(item_id))
    win.items_tab.fill_form()


def tree_rows(win):
    tree = win.items_tab.tree
    return [tree.item(i, "values") for i in tree.get_children()]


def shown(win):
    return win.summary_tab.text.get("1.0", "end").strip()


def test_the_window_opens_with_three_tabs_and_empty_data(window):
    window.update()
    assert window.title() == "Progress tracker" and window.status.get() == "Ready"
    notebook = window.nametowidget(window.winfo_children()[0])
    assert [notebook.tab(i, "text") for i in notebook.tabs()] == ["Items", "Record a day", "Summaries"]
    assert tree_rows(window) == [] and window.record_tab.rows == []
    assert "New record for" in window.record_tab.info_var.get()


def test_adding_an_item_with_the_form(window):
    fill_form(window, "Reading", "0", "300", "minutes", "60")
    window.items_tab.add()
    assert window.errors == [] and window.status.get() == "Added item #1: Reading"
    assert tree_rows(window) == [("1", "Reading", "enabled", "0-300 minutes", "60 minutes")]
    assert window.items_tab.name_var.get() == "" and window.items_tab.target_var.get() == ""   # form is cleared
    assert len(window.record_tab.rows) == 1                                                  # the record tab got the item


def test_a_bad_form_shows_an_error_and_changes_nothing(window):
    fill_form(window, "Reading", "abc")
    window.items_tab.add()
    assert window.errors == ["The minimum must be a number."] and tree_rows(window) == []
    assert window.status.get().startswith("Problem:")


def test_selecting_an_item_fills_the_boxes(window):
    fill_form(window, "Reading", "0", "300", "minutes", "60")
    window.items_tab.add()
    fill_form(window, "Stretching")
    window.items_tab.add()
    select(window, 1)
    tab = window.items_tab
    assert (tab.name_var.get(), tab.min_var.get(), tab.max_var.get(), tab.unit_var.get(), tab.target_var.get()) == \
        ("Reading", "0", "300", "minutes", "60")
    select(window, 2)
    assert (tab.name_var.get(), tab.min_var.get(), tab.target_var.get()) == ("Stretching", "", "")


def test_rename_toggle_range_target_and_remove_with_the_buttons(window):
    fill_form(window, "Reading", "0", "300", "minutes", "60")
    window.items_tab.add()
    select(window, 1)
    window.items_tab.name_var.set("Study")
    window.items_tab.rename()
    assert tree_rows(window)[0][1] == "Study"
    window.items_tab.target_var.set("")
    window.items_tab.set_target()
    assert tree_rows(window)[0][4] == "-"
    window.items_tab.min_var.set("0"); window.items_tab.max_var.set("20"); window.items_tab.unit_var.set("km")
    window.items_tab.set_range()
    assert tree_rows(window)[0][3] == "0-20 km"
    window.items_tab.toggle()
    assert tree_rows(window)[0][2] == "disabled" and window.record_tab.rows == []
    window.items_tab.toggle()
    assert tree_rows(window)[0][2] == "enabled" and len(window.record_tab.rows) == 1
    assert window.errors == []

    window.confirm_answer = False
    window.items_tab.remove()
    assert len(tree_rows(window)) == 1 and window.status.get() == "Nothing was removed."
    window.confirm_answer = True
    window.items_tab.remove()
    assert tree_rows(window) == []


def test_buttons_that_need_a_selected_item(window):
    for button in (window.items_tab.rename, window.items_tab.toggle, window.items_tab.set_range,
                   window.items_tab.set_target, window.items_tab.remove):
        window.errors.clear()
        button()
        assert window.errors == ["Select an item in the list first."]


def test_recording_a_day_with_the_record_tab(window):
    fill_form(window, "Reading", "0", "300", "minutes")
    window.items_tab.add()
    fill_form(window, "Stretching")
    window.items_tab.add()
    tab = window.record_tab
    tab.date_var.set("2025-12-05")
    tab.load_day()
    assert len(tab.rows) == 2 and tab.info_var.get() == "New record for 2025-12-05"
    tab.rows[0]["status"].set("in_progress")
    tab.rows[0]["percent"].set("40")
    tab.rows[0]["amount"].set("25")
    tab.rows[1]["status"].set("skipped")
    tab.note_var.set("tested in a window")
    tab.save()
    assert window.errors == [] and window.status.get() == "Saved the record for 2025-12-05. Completion: 20%"
    data = json.loads(Path(window.controller.data_file).read_text(encoding="utf-8"))["records"]["2025-12-05"]
    assert data["note"] == "tested in a window"
    assert [(e["status"], e["percent"], e["amount"]) for e in data["entries"]] == [("in_progress", 40.0, 25), ("skipped", 0.0, None)]
    # after saving, the form shows the saved day
    assert tab.info_var.get() == "Editing the existing record for 2025-12-05"
    assert tab.rows[0]["status"].get() == "in_progress" and tab.rows[0]["percent"].get() == "40"
    assert tab.note_var.get() == "tested in a window"


def test_the_boxes_that_do_not_apply_are_switched_off(window):
    fill_form(window, "Reading", "0", "300")
    window.items_tab.add()
    fill_form(window, "Stretching")
    window.items_tab.add()
    reading, stretching = window.record_tab.rows
    state = lambda widget: str(widget.cget("state"))
    assert state(reading["percent_entry"]) == "disabled" and state(reading["amount_entry"]) == "normal"
    assert state(stretching["amount_entry"]) == "disabled"                  # no amount range
    reading["status"].set("in_progress")
    assert state(reading["percent_entry"]) == "normal"
    reading["status"].set("skipped")
    assert state(reading["percent_entry"]) == "disabled" and state(reading["amount_entry"]) == "disabled"


def test_a_bad_day_is_not_saved_and_every_problem_is_shown(window):
    fill_form(window, "Reading", "0", "300")
    window.items_tab.add()
    fill_form(window, "Stretching")
    window.items_tab.add()
    tab = window.record_tab
    tab.date_var.set("2025-12-05")
    tab.load_day()
    tab.rows[0]["amount"].set("999")
    tab.rows[1]["status"].set("in_progress")
    tab.rows[1]["percent"].set("abc")
    tab.save()
    assert len(window.errors) == 1
    assert "Reading: Amount 999 is out of range" in window.errors[0] and "Stretching: Invalid percentage" in window.errors[0]
    assert not Path(window.controller.data_file).read_text(encoding="utf-8").count("2025-12-05")
    assert tab.rows[0]["amount"].get() == "999"                              # what was typed stays on screen


def test_the_day_buttons_and_a_bad_date(window):
    fill_form(window, "Reading")
    window.items_tab.add()
    tab = window.record_tab
    tab.date_var.set("2025-12-31")
    tab.shift(1)
    assert tab.date_var.get() == "2026-01-01"
    tab.shift(-2)
    assert tab.date_var.get() == "2025-12-30"
    tab.date_var.set("not a date")
    tab.shift(1)
    assert window.errors and "Invalid date" in window.errors[-1] and tab.date_var.get() == "not a date"
    window.errors.clear()
    tab.load_day()
    assert "Invalid date" in window.errors[-1]


def test_loading_a_day_that_was_saved_elsewhere(window):
    fill_form(window, "Reading", "0", "300", "minutes")
    window.items_tab.add()
    window.controller.save_record("2025-12-05", [row(1, "completed", amount="77")], "saved by the command line")
    tab = window.record_tab
    tab.date_var.set("2025-12-05")
    tab.load_day()
    assert tab.rows[0]["amount"].get() == "77" and tab.note_var.get() == "saved by the command line"


def test_summaries_tab_shows_every_view(window):
    filled(window.controller)
    tab = window.summary_tab
    tab.date_var.set("2025-12-05")
    tab.days_var.set("5")
    expectations = {"summary": "Daily summary - 2025-12-05", "recap": "Note: note 5", "week": "Weekly summary",
                    "table": "last 5 days up to 2025-12-05", "trend": "Trends up to 2025-12-05",
                    "missing": "Missing entries - 2025-12-01 to 2025-12-05", "compare": "Comparison of two ranges"}
    for kind, expected in expectations.items():
        tab.show(kind)
        assert expected in shown(window), kind
        assert window.status.get() == f"Showing: {kind}"
    assert str(tab.text.cget("state")) == "disabled"                        # the result cannot be typed over


def test_summaries_tab_options(window):
    filled(window.controller)
    window.controller.toggle_item(2)
    tab = window.summary_tab
    tab.date_var.set("2025-12-05")
    tab.show("summary")
    assert "Running" in shown(window)
    tab.enabled_var.set(True)
    tab.show("summary")
    assert "Running" not in shown(window)
    tab.explain_var.set(True)
    tab.show("trend")
    assert "How each decision was made" in shown(window)


def test_summaries_tab_shows_a_problem_in_the_result_area(window):
    tab = window.summary_tab
    tab.date_var.set("2025-12-05")
    tab.show("summary")
    assert shown(window) == "Problem: Nothing recorded for 2025-12-05." and window.status.get().startswith("Problem:")
    tab.date_var.set("nonsense")
    tab.show("summary")
    assert "Invalid date" in shown(window)
    tab.date_var.set("2025-12-05")
    tab.days_var.set("x")
    tab.show("table")
    assert "days" in shown(window)
    assert window.errors == []                                              # these are shown in the page, not in pop-ups


def test_a_value_typed_in_one_tab_is_seen_in_the_others(window):
    fill_form(window, "Reading", "0", "300", "minutes", "60")
    window.items_tab.add()
    window.record_tab.date_var.set("2025-12-05")
    window.record_tab.load_day()
    window.record_tab.rows[0]["amount"].set("45")
    window.record_tab.save()
    window.summary_tab.date_var.set("2025-12-05")
    window.summary_tab.show("summary")
    assert "amount: 45 minutes" in shown(window) and "target: 45/60 minutes - 75%" in shown(window)


def test_launch_reports_a_missing_screen_as_a_normal_error(monkeypatch, tmp_path):
    tk = pytest.importorskip("tkinter")
    gui = pytest.importorskip("gui")

    def no_screen(controller):
        raise tk.TclError("no display name and no $DISPLAY environment variable")

    monkeypatch.setattr(gui, "TrackerWindow", no_screen)
    with pytest.raises(AppError, match="could not be opened"):
        gui.launch(tmp_path / "d.json")


def test_the_gui_command_starts_the_window_with_the_right_files(monkeypatch, tmp_path):
    gui = pytest.importorskip("gui")
    calls = []
    monkeypatch.setattr(gui, "launch", lambda *args: calls.append(args))
    assert main(["--data-file", str(tmp_path / "d.json"), "--config-file", str(tmp_path / "c.json"), "gui"]) == 0
    assert len(calls) == 1 and calls[0][0] == tmp_path / "d.json" and calls[0][1] == tmp_path / "c.json"


def test_the_gui_command_explains_when_tkinter_is_missing(monkeypatch, tmp_path, capsys):
    monkeypatch.setitem(sys.modules, "gui", None)           # makes "import gui" fail like a Python without tkinter
    assert main(["--data-file", str(tmp_path / "d.json"), "gui"]) == 1
    err = capsys.readouterr().err
    assert "tkinter" in err and "python3-tk" in err


def test_the_status_bar_tells_the_truth_about_enable_and_disable(window):
    fill_form(window, "Reading")
    window.items_tab.add()
    select(window, 1)
    window.items_tab.toggle()
    assert window.status.get() == "Disabled Reading"
    window.items_tab.toggle()
    assert window.status.get() == "Enabled Reading"