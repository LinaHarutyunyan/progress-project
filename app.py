from __future__ import annotations


import argparse
import json
import math
import os
import sys
import tempfile
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta
from pathlib import Path

STATUSES = ("completed", "skipped", "in_progress")
STATUS_SHORTCUTS = {"c": "completed", "s": "skipped", "p": "in_progress"}
DEFAULT_DATA_FILE = "store.json"
SCHEMA_VERSION = 2 # files written before week 2 have no version
DEFAULT_CONFIG_FILE = "app_config.json"
CONFIG_DEFAULTS = {"range_days": 7, "display_mode": "detailed"}
CONFIG_HELP = {
    "range_days": "default number of days for 'table' and 'report' (1-366)",
    "display_mode": "how results look: detailed (with bars) or compact",
}

DISPLAY_MODES = ("detailed", "compact")
MAX_TABLE_DAYS = 366
MAX_REPORT_DAYS = 3660
NOTE_MAX_LENGTH = 500


class AppError(Exception):
    """Raised for any user-facing error (bad input, missing item, ...)."""


def parse_status(text: str) -> str:
    value = text.strip().lower().replace("-", "_").replace(" ", "_")
    value = STATUS_SHORTCUTS.get(value, value)
    if value not in STATUSES:
        raise AppError(
            f"Invalid status '{text}'. Use completed (c), skipped (s) or in_progress (p)."
        )
    return value


def parse_percent(text) -> float:
    try:
        value = float(str(text).strip().rstrip("%"))
    except ValueError:
        raise AppError(f"Invalid percentage '{text}'. Enter a number from 0 to 100.")
    if not 0 <= value <= 100:
        raise AppError(f"Percentage {value:g} is out of range (0-100).")
    return value


def parse_date(text: str) -> str:
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise AppError(f"Invalid date '{text}'. Use the format YYYY-MM-DD.")


def validate_name(name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise AppError("Item name cannot be empty.")
    return name


def validate_range(low, high):
    """ Both limits must be finite numbers and low <= high."""
    for value in (low, high):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise AppError("Range limits must be finite numbers.")
    if low > high:
        raise AppError(f"Range minimum {low:g} is greater than maximum {high:g}.")
    return low, high


def parse_amount(text, low, high):
    """Amount typed by the user. Empty input means 'no amount' (returns None)."""
    text = str(text).strip()
    if text == "":
        return None
    try:
        value = float(text)
    except ValueError:
        raise AppError(f"Invalid amount '{text}'. Enter a number.")
    if not math.isfinite(value):
        raise AppError(f"Invalid amount '{text}'. Enter a number.")
    if not low <= value <= high:
        raise AppError(f"Amount {value:g} is out of range ({low:g}-{high:g}).")
    return value


def validate_note(text) -> str:
    if not isinstance(text, str):
        raise AppError("A note must be text.")
    text = " ".join(text.split())
    if not text:
        raise AppError("The note is empty. Use --clean to remove a note.")
    if len(text) > NOTE_MAX_LENGTH:
        raise AppError(f"The note is too long ({len(text)} characters, maximum {NOTE_MAX_LENGTH}).")
    return text


def parse_config_value(key: str, value):
    """Check one setting. Accepts text typed by the user or a value read from the file."""
    if key == "range_days":
        problem = f"range_days must be a whole number 1 to {MAX_TABLE_DAYS}."
        if isinstance(value, bool):
            raise AppError(problem)
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        try:
            number = int(str(value).strip())
        except ValueError:
            raise AppError(problem)
        if not 1 <= number <=MAX_TABLE_DAYS:
            raise AppError(problem)
        return number
    if key == "display_mode":
        mode = str(value).strip().lower()
        if mode not in DISPLAY_MODES:
            raise AppError(f"display_mode must be one of: {", ".join(DISPLAY_MODES)}.")
        return mode
    raise AppError(f"Unknown setting '{key}'. Available: {", ".join(CONFIG_DEFAULTS)}.")


def write_json_atomic(path, data) -> None:
    """Write to a temp file, then swap it in: a crash can never leave a half_written file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


@dataclass
class Item:
    id: int
    name: str
    enabled: bool = True
    # allowed range for the amount recorded each day; None = this item has no amount
    min_amount: float | None = None
    max_amount: float | None = None
    unit: str = ""

    def tracks_amount(self) -> bool:
        return self.min_amount is not None and self.max_amount is not None

    def range_text(self) -> str:
        if not self.tracks_amount():
            return "-"
        text = f"{self.min_amount:g}-{self.max_amount:g}"
        return f"{text} {self.unit}" if self.unit else text


@dataclass
class Entry:
    item_id: int
    name: str
    status: str
    percent: float
    amount: float | None = None

    def __post_init__(self):
        self.status = parse_status(self.status)
        if self.status == "completed":
            self.percent = 100.0
        elif self.status == "skipped":
            self.percent = 0.0
        else:
            self.percent = parse_percent(self.percent)
        if self.status == "skipped":
            self.amount = None
        elif self.amount is not None:
            if (isinstance(self.amount, bool) or not isinstance(self.amount, (int, float))) or not math.isfinite(self.amount):
                raise AppError("Amount must be a number.")


@dataclass
class Record:
    date: str
    entries: list = field(default_factory=list)
    note: str = "" # optional note for the whole day

    def completion(self):
        if not self.entries:
            return None
        return sum(e.percent for e in self.entries) / len(self.entries)


@dataclass
class ItemFilter:
    """Which items a view should include. The default (no filter) allows everything."""
    ids: frozenset | None = None  # only these item ids
    enabled_ids: frozenset | None = None # only items that are enabled right now

    @property
    def active(self) -> bool:
        return self.ids is not None or self.enabled_ids is not None

    def allows(self, item_id: int) -> None:
        return ((self.ids is None or item_id in self.ids)
                and (self.enabled_ids is None or item_id in self.enabled_ids))

    def apply(self, record: Record) -> Record:
        """A copy of the record that only has the allowed entries (the note is kept)."""
        return Record(record.date, [e for e in record.entries if self.allows(e.item_id)], record.note)

    def describe(self) -> str:
        parts = []
        if self.ids is not None:
            parts.append("items " + ", ".join(str(i) for i in sorted(self.ids)))
        if self.enabled_ids is not None:
            parts.append("enabled items only")
        return "; ".join(parts)


class Store:
    def __init__(self, path, config_path=None):
        self.path = Path(path)
        self.config_path = Path(config_path) if config_path else self.path.with_name(DEFAULT_CONFIG_FILE)
        if self.config_path.resolve() == self.path.resolve():
            raise AppError("The data file and the config file must be different files.")
        self.next_id = 1
        self.items: list[Item] = []
        self.records: dict[str, Record] = {}
        self.load()

    def load(self):
        if not self.path.exists():
            return
        text = self.path.read_text(encoding="utf-8-sig")
        if not text.strip():
            return # an empty file is just a fresh start
        try:
            raw = json.loads(text)
            self.next_id = raw["next_id"]
            self.items = [Item(**a) for a in raw["items"]]
            self.records = {}
            for d, c in raw["records"].items():
                note = c.get("note", "") # files from before notes existed have none
                if not isinstance(note, str):
                    raise TypeError("a note must be text")
                self.records[d] = Record(d, [Entry(**e) for e in c["entries"]], note)
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise AppError(f"Data file '{self.path}' is corrupted: {exc}")

    def save(self):
        raw = {
            "version": SCHEMA_VERSION,
            "next_id": self.next_id,
            "items": [asdict(a) for a in self.items],
            "records": {d: asdict(c) for d, c in self.records.items()},
        }
        write_json_atomic(self.path, raw)

    def get_item(self, item_id: int) -> Item:
        for a in self.items:
            if a.id == item_id:
                return a
        raise AppError(f"No item with id {item_id}.")
    
    def add_item(self, name: str, min_amount=None, max_amount=None, unit: str = "") -> Item:
        name = validate_name(name)
        if any(a.name.lower() == name.lower() for a in self.items):
            raise AppError(f"Item '{name}' already exists.")
        unit = " ".join((unit or "").split())
        if (min_amount is None) != (max_amount is None):
            raise AppError("Give both a minimum and maximum amount ( or neither).")
        if min_amount is None and unit:
            raise AppError("A unit needs an amount range (--min and --max).")
        if min_amount is not None:
            validate_range(min_amount, max_amount)
        item = Item(self.next_id, name, True, min_amount, max_amount, unit)
        self.next_id += 1
        self.items.append(item)
        self.save()
        return item

    def remove_item(self, item_id: int) -> Item:
        a = self.get_item(item_id)
        self.items.remove(a)
        self.save()
        return a

    def rename_item(self, item_id: int, new_name: str):
        """Rename an item everywhere: the item itself and every stored history entry.
         
          Returns (old_name, item, number_of_history_entries_updated).
         """
        new_name = validate_name(new_name)
        item = self.get_item(item_id)
        if any(a.id != item_id and a.name.lower() == new_name.lower() for a in self.items):
            raise AppError(f"Item '{new_name}' already exists.")
        old_name = item.name
        item.name = new_name
        updated = 0
        for record in self.records.values():
            for e in record.entries:
                if e.item_id == item_id and e.name != new_name:
                    e.name = new_name
                    updated += 1
        self.save()
        return old_name, item, updated

    def set_enabled(self, item_id: int, enabled: bool):
        """Disable or enable an item. Returns (item, changed)."""
        item = self.get_item(item_id)
        changed = item.enabled != enabled
        item.enabled = enabled
        if changed:
            self.save()
        return item, changed

    def set_range(self, item_id: int, min_amount, max_amount, unit=None) -> Item:
        """Set the allowed amount range: Amounts already stored are not changed."""
        item = self.get_item(item_id)
        validate_range(min_amount, max_amount)
        item.min_amount, item.max_amount = min_amount, max_amount
        if unit is not None:
            item.unit = " ".join(unit.split())
        self.save()
        return item

    def clear_range(self, item_id: int) -> Item:
        item = self.get_item(item_id)
        item.min_amount = item.max_amount = None
        item.unit = ""
        self.save()
        return item

    def save_record(self, day: str, results: dict, note: str | None = None) -> Record:
        """Save one day. results = {item_id: (status, percent[, amount])}.

        Entries of items that are NOT in `results` (disabled or removed items)
        are kept as they were, so recording a day again never loses history.
        The day's note is kept too, unless a new `note` is given.
        """
        new_note = None if note is None else validate_note(note)
        items = {a.id: a for a in self.items}
        entries = []
        for item_id, value in results.items():
            status, percent, *rest = value
            amount = rest[0] if rest else None
            if item_id not in items:
                raise AppError(f"No item with id {item_id}.")
            item = items[item_id]
            if amount is not None and parse_status(status) != "skipped":
                if not item.tracks_amount():
                    raise AppError(
                        f"Item '{item.name}' has no amount range."
                        f"Set one first: set-range {item.id} --min A --max B")
                amount = parse_amount(amount, item.min_amount, item.max_amount)
            entries.append(Entry(item_id, item.name, status,
                                 0.0 if percent is None else percent, amount))
        old = self.records.get(day)
        if old:
            recorded = {e.item_id for e in entries}
            entries += [e for e in old.entries if e.item_id not in recorded]
        entries.sort(key=lambda e: e.item_id)
        record = Record(day, entries, new_note if new_note is not None else (old.note if old else ""))
        self.records[day] = record
        self.save()
        return record


    def set_note(self, day: str, text: str, append: bool = False) -> Record:
        record = self.records.get(day)
        if record is None:
            raise AppError(f"Nothing recorded for {day}. Record the day first, "
                           f"or use: record --date {day} --note \"...\"")
        text = validate_note(text)
        if append and record.note:
            text = validate_note(record.note + " | " + text)
        record.note = text
        self.save()
        return record

    def clear_note(self, day: str) -> bool:
        record = self.records.get(day)
        if record is None:
            raise AppError(f"Nothing recorded for {day}.")
        had_note = bool(record.note)
        record.note = ""
        if had_note:
            self.save()
        return had_note


    def get_config(self) -> dict:
        config = dict(CONFIG_DEFAULTS)
        if not self.config_path.exists():
            return config
        text = self.config_path.read_text(encoding="utf-8-sig")
        if not text.strip():
            return config
        hint = "Fix the file or run: app.py config reset"
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise AppError(f"Config file '{self.config_path}' is corrupted: {exc}.{hint}")
        if not isinstance(raw, dict):
            raise AppError(f"Config file '{self.config_path}' must contain a JSON object. {hint}")
        for key, value in raw.items():
            if key in CONFIG_DEFAULTS:
                try:
                    config[key] = parse_config_value(key, value)
                except AppError as exc:
                    raise AppError(f"Config file '{self.config_path}': {exc} {hint}")
        return config

    def set_config(self, key: str, value) -> dict:
        parsed = parse_config_value(key, value)
        config = self.get_config()
        config[key] = parsed
        write_json_atomic(self.config_path, config)
        return config

    def reset_config(self) -> dict:
        config = dict(CONFIG_DEFAULTS)
        write_json_atomic(self.config_path, config)
        return config


    def make_filter(self, ids=None, enabled_only: bool = False) -> ItemFilter:
        if ids is not None:
            known = {a.id for a in self.items}
            known.update(e.item_id for r in self.records.values() for e in r.entries)
            unknown = sorted(set(ids) - known)
            if unknown:
                raise AppError("No item with id " + ", ".join(str(i) for i in unknown) + ".")
        enabled_ids = frozenset(a.id for a in self.items if a.enabled) if enabled_only else None
        return ItemFilter(frozenset(ids) if ids is not None else None, enabled_ids)

    def table_columns(self, dates: list, flt: ItemFilter) -> list:
        """(item_id, name) for every item that should get a column. Removed items
        show up too if they have history inside the dates."""
        names = {a.id: a.name for a in self.items}
        for d in dates:
            record = self.records.get(d)
            if record:
                for e in record.entries:
                    names.setdefault(e.item_id, e.name)
        return [(i, names[i]) for i in sorted(names) if flt.allows(i)]
    

    def week_days(self, day: str) -> list:

        d = date.fromisoformat(day)
        monday = d - timedelta(days=d.weekday())
        return [(monday + timedelta(days=i)).isoformat() for i in range(7)]

    def weekly_stats(self, day: str, flt: ItemFilter | None = None) -> dict:
        flt = flt or ItemFilter()
        days = self.week_days(day)
        daily = {}
        per_item: dict[str, list] = {}
        for d in days:
            record = flt.apply(self.records[d]) if d in self.records else None
            daily[d] = record.completion() if record else None
            if record:
                for e in record.entries:
                    per_item.setdefault(e.name, []).append(e.percent)
        done = [v for v in daily.values() if v is not None]
        return{
            "days": daily,
            "average": sum(done) / len(done) if done else None,
            "recorded_days": len(done),
            "per_item": {n: sum(v) / len(v) for n, v in per_item.items()},
        }


def bar(percent: float, width: int = 20) -> str:
    filled = round(width * percent / 100)
    return "[" + "#" * filled + "-" * (width - filled) + "]"


def ask(prompt: str, parser, input_fn):
    while True:
        try:
            return parser(input_fn(prompt))
        except AppError as exc:
            print(f"  ! {exc}")


def cmd_add(store, args):
    a = store.add_item(" ".join(args.name), args.min, args.max, args.unit or "")
    print(f"Added item #{a.id}: {a.name}")
    if a.tracks_amount():
        print(f" amount range: {a.range_text()}")


def cmd_list(store, args):
    if not store.items:
        print("No items yet. Add one with: app.py add \"Item A\"")
        return
    width = max(len(a.name) for a in store.items + [Item(0, "Item")])
    print(f"{'Id':>3} {'Item':<{width}}  {'State':<8} Amount range")
    for a in store.items:
        state = "enabled" if a.enabled else "disabled"
        print(f"{a.id:>3}  {a.name:<{width}} {state:<8} {a.range_text()}")


def cmd_remove(store, args):
    a = store.remove_item(args.id)
    print(f"Removed item #{a.id}: {a.name}")


def cmd_rename(store, args):
    old_name, item, updated = store.rename_item(args.id, " ".join(args.name))
    if old_name == item.name:
        print(f"Item #{item.id} is already named '{item.name}'.")
        return
    print(f"Renamed item #{item.id}: {old_name} -> {item.name}")
    print(f" history entries updated: {updated}")


def cmd_disable(store, args):
    item, changed = store.set_enabled(args.id, False)
    if not changed:
        print(f"Item #{item.id} ({item.name}) is already disabled.")
        return
    print(f"Disabled item #{item.id}: {item.name}")
    print(" Its history is kept. It will not be asked about in 'record'.")


def cmd_enable(store, args):
    item, changed = store.set_enabled(args.id, True)
    if not changed:
        print(f"Item #{item.id} ({item.name}) is already enabled.")
        return
    print(f"Enabled item #{item.id}: {item.name}")


def cmd_set_range(store, args):
    if args.clear:
        if args.min is not None or args.max is not None:
            raise AppError("Use either --clear or --min/--max, not both.")
        item = store.clear_range(args.id)
        print(f"Item #{item.id} ({item.name}) no longer records an amount.")
        return
    if args.min is None or args.max is None:
        raise AppError("Give both --min and --max (or use --clear).")
    item = store.set_range(args.id, args.min, args.max, args.unit)
    print(f"Item #{item.id} ({item.name}): amount range {item.range_text()}")


def cmd_record(store, args, input_fn=input):
    if not store.items:
        raise AppError("No items to record. Add some first.")
    active = [a for a in store.items if a.enabled]
    if not active:
        raise AppError("All items are disabled. Enable one first: app.py enable ID")
    day = parse_date(args.date) if args.date else date.today().isoformat()
    note = getattr(args, "note", None)
    if note is not None:
        note = validate_note(note)
    if day in store.records:
        print(f"Note: updating the existing record for {day}.")
    print(f"Record for {day}")
    print("Status: [c]ompleted, [s]kipped, [p] in_progress")
    results = {}
    for a in active:
        status = ask(f"- {a.name}: ", parse_status, input_fn)
        percent = None
        if status == "in_progress":
            percent = ask("    Percentage done (0-100): ", parse_percent, input_fn)
        amount = None
        if status != "skipped" and a.tracks_amount():
            amount = ask(f" Amount ({a.range_text()}, Enter to skip): ",
                         lambda text, a=a: parse_amount(text, a.min_amount, a.max_amount),
                         input_fn)
        results[a.id] = (status, percent, amount) 
    record = store.save_record(day, results, note)
    print(f"Saved. Completion for {day}: {record.completion():.0f}%")
    if note is not None:
        print(f"Note saved: {record.note}")


def format_entry_line(e: Entry, units: dict, mode: str) -> str:
    label = e.status.replace("_", " ")
    if mode == "compact":
        line = f" {e.name}: {e.percent:.0f}% ({label})"
    else:
        line = f" {e.name:<25} {bar(e.percent)} {e.percent:>3.0f}% ({label})"
    if e.amount is not None:
        unit = units.get(e.item_id, "")
        line += f" amount: {e.amount:g}" + (f" {unit}" if unit else "")
    return line

def print_daily(record: Record, units=None, mode: str = "detailed"):
    units = units or {}
    print(f"Daily summary - {record.date}")
    completion = record.completion()
    if completion is None:
        print(" No entries.")
        return
    for e in record.entries:
        print(format_entry_line(e, units, mode))
    print(f"Overall: {completion:.0f}%")


def view_options(store, args):
    """The display mode and the item filter a view command should use."""
    mode = getattr(args, "mode", None) or store.get_config()["display_mode"]
    flt = store.make_filter(getattr(args, "items", None), getattr(args, "enabled_only", False))
    return mode, flt

def cmd_summary(store, args):
    day = parse_date(args.date) if args.date else date.today().isoformat()
    if day not in store.records:
        raise AppError(f"Nothing recorded for {day}.")
    mode, flt = view_options(store, args)
    record = flt.apply(store.records[day])
    if flt.active:
        print(f"Filter: {flt.describe()}")
    if not record.entries:
        print(f"No entries for {day} match the filter.")
        return
    print_daily(record, {a.id: a.unit for a in store.items}, mode)

def cmd_week(store, args):
    day = parse_date(args.date) if args.date else date.today().isoformat()
    mode, flt = view_options(store, args)
    stats = store.weekly_stats(day, flt)
    days = list(stats["days"])
    print(f"Weekly summary - {days[0]} to {days[-1]}")
    if flt.active:
        print(f"Filter: {flt.describe()}")
    for d, value in stats["days"].items():
        name = date.fromisoformat(d).strftime("%a")
        if value is None:
            # "no record": nothing was recorded that day; "no matching data": the filter hid it all
            text = "no record" if d not in store.records else "no matching data"
        elif mode == "compact":
            text = f"{value:>3.0f}%"
        else:
            text = f"{bar(value)} {value:>3.0f}%"
        print(f"  {name} {d}  {text}")
    if stats["average"] is None:
        print("No matching data this week." if flt.active else "No records this week.")
        return
    print("By item:")
    for name, avg in stats["per_item"].items():
        print(f"  {name:<25} {avg:>3.0f}%")
    print(f"Weekly average: {stats['average']:.0f}% "
          f"({stats['recorded_days']} of 7 days recorded)")



def short(text: str, width: int = 12) -> str:
    return text if len(text) <= width else text[: width - 1] + "." 


def cmd_table(store, args):
    """One row per date, one column per item (task 4)."""
    config = store.get_config()
    mode = args.mode or config["display_mode"]
    days = args.days if args.days is not None else config["range_days"]
    if not 1 <= days <= MAX_TABLE_DAYS:
        raise AppError(f"--days must be a number from 1 to {MAX_TABLE_DAYS}.")
    flt = store.make_filter(args.items, args.enabled_only)
    end = parse_date(args.date) if args.date else date.today().isoformat()
    if args.recorded_only:
        dates = sorted(d for d in store.records if d <= end)[-days:]
        what = f"last {len(dates)} recorded dates"
    else:
        last = date.fromisoformat(end)
        dates = [(last - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
        what = f"last {days} days"
    print(f"Progress table - {what} up to {end} (percent done)")
    if flt.active:
        print(f"Filter: {flt.describe()}")
    if not dates:
        print("Nothing recorded yet.")
        return
    columns = store.table_columns(dates, flt)
    if not columns:
        print("No items to show.")
        return
    heads = [short(name) for _, name in columns]
    widths = [max(len(h), 4) for h in heads]
    print("Date".ljust(10) + "".join("  " + h.rjust(w) for h, w in zip(heads, widths)))
    print("-" * 10 + "".join("  " + "-" * w for w in widths))
    for d in dates:
        record = store.records.get(d)
        by_id = {e.item_id: e for e in record.entries} if record else {}
        cells = []
        for (item_id, _), w in zip(columns, widths):
            e = by_id.get(item_id)
            if e is None:
                text = "-"
            else:
                text = f"{e.percent:.0f}" if mode == "compact" else f"{e.percent:.0f}%"
            cells.append("  " + text.rjust(w))
        print(d.ljust(10) + "".join(cells))
    print("'-' means nothing was recorded for that item on that date.")


def cmd_recap(store, args):
    """Progress values plus the note for one date (task 7)."""
    day = parse_date(args.date) if args.date else date.today().isoformat()
    if day not in store.records:
        raise AppError(f"Nothing recorded for {day}.")
    mode, flt = view_options(store, args)
    full = store.records[day]
    record = flt.apply(full)
    print(f"Daily recap - {day} ({date.fromisoformat(day).strftime('%A')})")
    if flt.active:
        print(f"Filter: {flt.describe()}")
    units = {a.id: a.unit for a in store.items}
    if record.entries:
        for e in record.entries:
            print(format_entry_line(e, units, mode))
        counts = {s: sum(1 for e in record.entries if e.status == s) for s in STATUSES}
        print(f"Overall: {record.completion():.0f}%  ({counts['completed']} completed, "
              f"{counts['in_progress']} in progress, {counts['skipped']} skipped)")
    else:
        print("  No entries match the filter.")
    print(f"Note: {full.note}" if full.note else "Note: (none)")


def cmd_note(store, args):
    day = parse_date(args.date) if args.date else date.today().isoformat()
    if args.clear:
        if args.text:
            raise AppError("Use either --clear or a note text, not both.")
        if store.clear_note(day):
            print(f"Note removed for {day}.")
        else:
            print(f"{day} has no note.")
        return
    if not args.text:
        raise AppError("Give the note text (or use --clear).")
    record = store.set_note(day, " ".join(args.text), append=args.append)
    print(f"Note saved for {day}: {record.note}")


def cmd_config(store, args):
    action = getattr(args, "config_action", None) or "show"
    if action == "set":
        config = store.set_config(args.key, args.value)
        print(f"Saved: {args.key} = {config[args.key]}")
    elif action == "reset":
        store.reset_config()
        print("Configuration reset to the defaults.")
    else:
        config = store.get_config()
        print(f"Configuration ({store.config_path}):")
        for key, value in config.items():
            print(f"  {key:<13} {str(value):<9} {CONFIG_HELP[key]}")


def build_report(store, start: str, end: str, flt: ItemFilter | None = None) -> dict:
    """The structured summary for start..end (both inclusive) as a plain dict."""
    flt = flt or ItemFilter()
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first > last:
        raise AppError("The start date is after the end date.")
    span = (last - first).days + 1
    if span > MAX_REPORT_DAYS:
        raise AppError(f"The range is too long ({span} days, maximum {MAX_REPORT_DAYS}).")
    current = {a.id: a for a in store.items}

    def blank(name):
        return {"name": name, "percents": [], "counts": {s: 0 for s in STATUSES}, "amounts": []}

    stats, days_out, completions = {}, [], []
    for d in sorted(k for k in store.records if start <= k <= end):
        record = store.records[d]
        filtered = flt.apply(record)
        completion = filtered.completion()
        if completion is not None:
            completions.append((d, completion))
        days_out.append({
            "date": d,
            "completion": None if completion is None else round(completion, 2),
            "note": record.note,
            "entries": [{"item_id": e.item_id, "name": e.name, "status": e.status,
                         "percent": e.percent, "amount": e.amount} for e in filtered.entries],
        })
        for e in filtered.entries:
            s = stats.setdefault(e.item_id, blank(e.name))
            s["name"] = e.name  # days are in order, so the newest name wins
            s["percents"].append(e.percent)
            s["counts"][e.status] += 1
            if e.amount is not None:
                s["amounts"].append(e.amount)
    for a in store.items:  # items with no entries in the range still get a line
        if flt.allows(a.id):
            stats.setdefault(a.id, blank(a.name))

    items_out = []
    for item_id in sorted(stats):
        s, a = stats[item_id], current.get(item_id)
        p, amounts = s["percents"], s["amounts"]
        items_out.append({
            "item_id": item_id,
            "name": a.name if a else s["name"],
            "enabled": bool(a and a.enabled),
            "removed": a is None,
            "unit": a.unit if a else "",
            "recorded_days": len(p),
            "average_percent": round(sum(p) / len(p), 2) if p else None,
            "status_counts": s["counts"],
            "amount": ({"count": len(amounts), "total": round(sum(amounts), 2),
                        "average": round(sum(amounts) / len(amounts), 2),
                        "min": min(amounts), "max": max(amounts)} if amounts else None),
        })

    def day_info(pair):
        return None if pair is None else {"date": pair[0], "completion": round(pair[1], 2)}

    return {
        "report_version": 1,
        "generated_on": date.today().isoformat(),
        "range": {"from": start, "to": end, "days": span, "recorded_days": len(days_out)},
        "filters": {"items": sorted(flt.ids) if flt.ids is not None else None,
                    "enabled_only": flt.enabled_ids is not None},
        "overall": {
            "average_completion": (round(sum(c for _, c in completions) / len(completions), 2)
                                   if completions else None),
            "best_day": day_info(max(completions, key=lambda c: c[1]) if completions else None),
            "worst_day": day_info(min(completions, key=lambda c: c[1]) if completions else None),
        },
        "items": items_out,
        "days": days_out,
    }


def cmd_report(store, args):
    """Save a structured summary file for a chosen range (task 5)."""
    config = store.get_config()
    end = parse_date(args.end) if args.end else date.today().isoformat()
    if args.start:
        start = parse_date(args.start)
    else:
        start = (date.fromisoformat(end) - timedelta(days=config["range_days"] - 1)).isoformat()
    flt = store.make_filter(args.items, args.enabled_only)
    report = build_report(store, start, end, flt)
    out = Path(args.out) if args.out else Path(f"report_{start}_{end}.json")
    if out.resolve() in {store.path.resolve(), store.config_path.resolve()}:
        raise AppError("The report cannot replace the data or config file. Choose another --out name.")
    write_json_atomic(out, report)
    average = report["overall"]["average_completion"]
    print(f"Report for {start} to {end} saved to {out}")
    print(f"  recorded days: {report['range']['recorded_days']}, average completion: "
          + ("n/a" if average is None else f"{average:.0f}%"))


def number_arg(text):
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not a number")
    if not math.isfinite(value):
        raise argparse.ArgumentTypeError(f"'{text}' is not a finite number")
    return value


def add_filter_args(s):
    s.add_argument("--items", type=int, nargs="+", metavar="ID", help="only include these items")
    s.add_argument("--enabled-only", action="store_true",
                   help="leave out disabled (and removed) items")


def add_view_args(s):
    add_filter_args(s)
    s.add_argument("--mode", choices=DISPLAY_MODES, help="display mode (default: from the config)")


def build_parser():
    p = argparse.ArgumentParser(prog="app.py", description="Item status tool")
    p.add_argument("--data-file", default=DEFAULT_DATA_FILE,
                   help=f"JSON file used for storage (default: {DEFAULT_DATA_FILE})")
    p.add_argument("--config-file",
                   help=f"JSON file for the settings (default: {DEFAULT_CONFIG_FILE} next to the data file)")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("add", help="add an item")
    s.add_argument("name", nargs="+", help="item name")
    s.add_argument("--min", type=number_arg, help="smallest allowed amount per entry")
    s.add_argument("--max", type=number_arg, help="largest allowed amount per entry")
    s.add_argument("--unit", help="unit of the amount, e.g. minutes")
    s.set_defaults(func=cmd_add)

    s = sub.add_parser("list", help="list items")
    s.set_defaults(func=cmd_list)

    s = sub.add_parser("remove", help="remove an item by id")
    s.add_argument("id", type=int)
    s.set_defaults(func=cmd_remove)

    s = sub.add_parser("rename", help="rename an item (history is updated too)")
    s.add_argument("id", type=int)
    s.add_argument("name", nargs="+", help="new name")
    s.set_defaults(func=cmd_rename)

    s = sub.add_parser("disable", help="stop asking about an item (history is kept)")
    s.add_argument("id", type=int)
    s.set_defaults(func=cmd_disable)

    s = sub.add_parser("enable", help="enable a disabled item again")
    s.add_argument("id", type=int)
    s.set_defaults(func=cmd_enable)

    s = sub.add_parser("set-range", help="set the allowed amount range of an item")
    s.add_argument("id", type=int)
    s.add_argument("--min", type=number_arg, help="smallest allowed amount")
    s.add_argument("--max", type=number_arg, help="largest allowed amount")
    s.add_argument("--unit", help="unit of the amount, e.g. minutes")
    s.add_argument("--clear", action="store_true", help="stop recording an amount for this item")
    s.set_defaults(func=cmd_set_range)

    s = sub.add_parser("record", help="record statuses for a date")
    s.add_argument("--date", help="YYYY-MM-DD (default: today)")
    s.add_argument("--note", help="optional note for the day")
    s.set_defaults(func=cmd_record)

    s = sub.add_parser("note", help="add, change or remove the note of a recorded day")
    s.add_argument("text", nargs="*", help="the note text")
    s.add_argument("--date", help="YYYY-MM-DD (default: today)")
    s.add_argument("--append", action="store_true", help="add to the existing note")
    s.add_argument("--clear", action="store_true", help="remove the note")
    s.set_defaults(func=cmd_note)

    s = sub.add_parser("summary", help="show a daily summary")
    s.add_argument("--date", help="YYYY-MM-DD (default: today)")
    add_view_args(s)
    s.set_defaults(func=cmd_summary)

    s = sub.add_parser("week", help="show the weekly summary (Mon-Sun)")
    s.add_argument("--date", help="any date in the week, YYYY-MM-DD (default: today)")
    add_view_args(s)
    s.set_defaults(func=cmd_week)

    s = sub.add_parser("table", help="table of recent progress: one row per date, one column per item")
    s.add_argument("--date", help="last date shown, YYYY-MM-DD (default: today)")
    s.add_argument("--days", type=int, help="how many dates (default: range_days from the config)")
    s.add_argument("--recorded-only", action="store_true",
                   help="show the last recorded dates instead of calendar days")
    add_view_args(s)
    s.set_defaults(func=cmd_table)

    s = sub.add_parser("recap", help="progress values plus the note for one date")
    s.add_argument("--date", help="YYYY-MM-DD (default: today)")
    add_view_args(s)
    s.set_defaults(func=cmd_recap)

    s = sub.add_parser("report", help="save a structured summary report (JSON) for a date range")
    s.add_argument("--from", dest="start", help="first date, YYYY-MM-DD (default: range_days before --to)")
    s.add_argument("--to", dest="end", help="last date, YYYY-MM-DD (default: today)")
    s.add_argument("--out", help="report file (default: report_<from>_<to>.json)")
    add_filter_args(s)
    s.set_defaults(func=cmd_report)

    s = sub.add_parser("config", help="show or change the saved settings")
    cs = s.add_subparsers(dest="config_action")
    cs.add_parser("show", help="show the current settings")
    c = cs.add_parser("set", help="change one setting")
    c.add_argument("key", help="range_days or display_mode")
    c.add_argument("value")
    cs.add_parser("reset", help="go back to the default settings")
    s.set_defaults(func=cmd_config)
    return p


def main(argv=None, input_fn=input):
    args = build_parser().parse_args(argv)
    try:
        store = Store(args.data_file, args.config_file)
        if args.func is cmd_record:
            cmd_record(store, args, input_fn)
        else:
            args.func(store, args)
    except AppError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())