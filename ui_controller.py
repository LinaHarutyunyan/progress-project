"""Everything the window does, without any window code.

gui.py only draws widgets and calls these methods, so all the behaviour can be
tested without opening a window. Text typed in the window arrives here as plain
strings; this file checks it with the same rules as the command line.
"""
from __future__ import annotations

import contextlib
import io
import math
from datetime import date

from app import STATUSES, Item, Store, main, parse_amount, parse_percent, parse_status
from common import AppError, parse_date


def _number(text: str, label: str):
    """Text from an entry box -> number. Empty -> None."""
    text = text.strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        raise AppError(f"{label} must be a number.")
    if not math.isfinite(value):
        raise AppError(f"{label} must be a number.")
    return value


class Controller:
    def __init__(self, data_file, config_file=None, snapshot_dir=None):
        self.data_file = data_file
        self.config_file = config_file
        self.snapshot_dir = snapshot_dir

    def store(self) -> Store:
        """A fresh Store every time, so the window always shows what is really in the file."""
        return Store(self.data_file, self.config_file, self.snapshot_dir)

    # ------------------------------------------------------------ items
    def item_rows(self) -> list:
        """[(id, name, state, amount range, daily target)] as text, for the item list."""
        from app import target_text
        return [(a.id, a.name, "enabled" if a.enabled else "disabled", a.range_text(), target_text(a))
                for a in self.store().items]

    def item_details(self, item_id: int) -> dict:
        """The values of one item as text, to fill the edit boxes."""
        item = self.store().get_item(item_id)

        def text(value):
            return "" if value is None else f"{value:g}"

        return {"name": item.name, "min": text(item.min_amount), "max": text(item.max_amount),
                "unit": item.unit, "target": text(item.target), "enabled": item.enabled}

    def add_item(self, name, min_text="", max_text="", unit="", target_text="") -> str:
        item = self.store().add_item(name, _number(min_text, "The minimum"), _number(max_text, "The maximum"),
                                     unit, _number(target_text, "The target"))
        return f"Added item #{item.id}: {item.name}"

    def rename_item(self, item_id: int, name: str) -> str:
        old, item, updated = self.store().rename_item(item_id, name)
        return f"Renamed {old} -> {item.name} ({updated} history entries updated)"

    def toggle_item(self, item_id: int) -> str:
        store = self.store()
        item = store.get_item(item_id)
        was_enabled = item.enabled           # read it BEFORE changing it
        store.set_enabled(item_id, not was_enabled)
        return f"{'Disabled' if was_enabled else 'Enabled'} {item.name}"

    def set_range(self, item_id: int, min_text="", max_text="", unit="") -> str:
        """Both limits empty = stop recording an amount for this item."""
        store = self.store()
        low, high = _number(min_text, "The minimum"), _number(max_text, "The maximum")
        if low is None and high is None:
            item = store.clear_range(item_id)
            return f"{item.name} no longer records an amount"
        if low is None or high is None:
            raise AppError("Give both the minimum and the maximum (or leave both empty).")
        item = store.set_range(item_id, low, high, unit)
        return f"{item.name}: amount range {item.range_text()}"

    def set_target(self, item_id: int, target_text="") -> str:
        """Empty = remove the target."""
        store = self.store()
        value = _number(target_text, "The target")
        if value is None:
            had = store.clear_target(item_id)
            return "Target removed" if had else "That item has no target"
        item = store.set_target(item_id, value)
        return f"{item.name}: daily target {value:g}"

    def remove_item(self, item_id: int) -> str:
        item = self.store().remove_item(item_id)
        return f"Removed {item.name} (its history is kept)"

    # ------------------------------------------------------------ recording a day
    def record_form(self, day_text: str) -> dict:
        """What the record tab shows for a date: one row per enabled item, filled in from the
        existing record if there is one."""
        day = parse_date(day_text)
        store = self.store()
        record = store.records.get(day)
        existing = {e.item_id: e for e in record.entries} if record else {}
        rows = []
        for item in (a for a in store.items if a.enabled):
            e = existing.get(item.id)
            rows.append({
                "item_id": item.id,
                "name": item.name,
                "status": e.status if e else "completed",
                "percent": f"{e.percent:g}" if e and e.status == "in_progress" else "",
                "amount": f"{e.amount:g}" if e and e.amount is not None else "",
                "tracks_amount": item.tracks_amount(),
                "hint": f"{item.range_text()}" if item.tracks_amount() else "",
            })
        return {"day": day, "exists": record is not None, "rows": rows, "note": record.note if record else ""}

    def save_record(self, day_text: str, rows: list, note_text: str = "") -> str:
        """rows = [{"item_id", "status", "percent", "amount"}] with the texts from the window.

        Every row is checked; if anything is wrong NOTHING is saved and the message lists all problems.
        """
        day = parse_date(day_text)
        store = self.store()
        items = {a.id: a for a in store.items if a.enabled}
        results, problems = {}, []
        for row in rows:
            item = items.get(row["item_id"])
            if item is None:
                problems.append(f"Item {row['item_id']} is not an enabled item.")
                continue
            try:
                status = parse_status(row["status"])
                percent = parse_percent(row["percent"]) if status == "in_progress" else None
                amount = None
                if status != "skipped" and item.tracks_amount():
                    amount = parse_amount(row["amount"], item.min_amount, item.max_amount)
                results[item.id] = (status, percent, amount)
            except AppError as exc:
                problems.append(f"{item.name}: {exc}")
        if not results and not problems:
            raise AppError("There are no enabled items to record.")
        if problems:
            raise AppError("Nothing was saved:\n" + "\n".join(problems))
        existed = day in store.records
        record = store.save_record(day, results)
        note = note_text.strip()
        if note:
            store.set_note(day, note)
        elif record.note:
            store.clear_note(day)
        return f"{'Updated' if existed else 'Saved'} the record for {day}. Completion: {record.completion():.0f}%"

    # ------------------------------------------------------------ summaries (same text as the command line)
    def run(self, *argv) -> tuple:
        """Run a command line command and return (exit code, its output as text)."""
        base = ["--data-file", str(self.data_file)]
        if self.config_file:
            base += ["--config-file", str(self.config_file)]
        if self.snapshot_dir:
            base += ["--snapshot-dir", str(self.snapshot_dir)]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(base + [str(a) for a in argv])
            except SystemExit as exc:  # argparse stops with SystemExit on a bad option
                code = exc.code if isinstance(exc.code, int) else 1
        return code, (out.getvalue() + err.getvalue()).strip("\n")

    def view(self, kind: str, day_text: str = "", days_text: str = "7", enabled_only: bool = False,
             explain: bool = False) -> str:
        """Text for the summaries tab. kind: summary, recap, week, table, trend, missing, compare."""
        day = parse_date(day_text) if day_text.strip() else date.today().isoformat()
        try:
            days = int(days_text.strip() or "7")
        except ValueError:
            raise AppError("The number of days must be a whole number.")
        if days < 1:
            raise AppError("The number of days must be at least 1.")
        if kind in ("summary", "recap", "week"):
            argv = [kind, "--date", day]
        elif kind == "table":
            argv = ["table", "--date", day, "--days", days]
        elif kind == "trend":
            argv = ["trend", "--date", day] + (["--explain"] if explain else [])
        elif kind == "missing":
            first = date.fromisoformat(day).toordinal() - days + 1
            argv = ["missing", "--from", date.fromordinal(max(first, 1)).isoformat(), "--to", day]
        elif kind == "compare":
            argv = ["compare", "--last", days]
        else:
            raise AppError(f"Unknown view '{kind}'.")
        if enabled_only:
            argv.append("--enabled-only")
        code, text = self.run(*argv)
        if code != 0:
            raise AppError(text.replace("Error: ", "", 1))
        return text