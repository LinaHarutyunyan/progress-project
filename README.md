# Project

**Keywords:** `cli`, `status-percentages`, `json-history`, `targets`, `trends`

## What we think this project is

We think this project is a **personal progress tracker**: a small command-line program for following
things you want to do regularly (reading, running, studying, any habit or goal) and seeing, over time,
whether you are keeping up.

How we understand it:

* **Items** are the things you track. The program never says what they are; anything you can check every day works.
* **Every day you record one entry per item**: *completed*, *skipped* or *in progress* (with a percentage).
  An item can also record an **amount** (for example minutes or a count) inside an allowed range.
  A day can have a short **note**.
* **Everything is kept as history** in a JSON file, so a day, a week or any range can be looked at later.
  Renaming or disabling an item never destroys that history.
* **The program turns the history into answers**: how a day or a week went, a table of recent days,
  a saved report, and (Week 3) whether the daily **targets** were reached, how two periods **compare**,
  which days are **missing**, and whether each item is **improving, declining or stable**, with the reason.
* It is built to stay correct when it is run again and again and the data keeps growing.

The idea behind it is that a few seconds of honest input each day becomes a picture of progress over weeks.
Week 1 built the base (items, daily records, summaries), Week 2 added editing and reporting features,
and Week 3 added analysis (targets, comparing, missing days, trends), saved states, export and a window.

## Prerequisites

* Python 3.10+
* `pip`
* `pytest`
* `tkinter` only for the window (`python app.py gui`). It comes with Python on Windows and macOS;
  on Linux install it with `sudo apt install python3-tk`. Everything else works without it.

## 1. Clone & Enter Directory

```bash
git clone <repo-url>
cd <repo-folder>
```

## 2. Virtual Environment

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### Windows (CMD)

```cmd
python -m venv .venv
.venv\Scripts\activate.bat
```

## 3. Install Dependencies

```bash
pip install pytest
```

## 4. Verify CLI

```bash
python app.py --help
```

## 5. Run Commands

### Manage Items

```bash
python app.py add "Item 1"
python app.py add "Item 2" --min 0 --max 300 --unit minutes
python app.py add "Item 3" --min 0 --max 300 --unit minutes --target 60
python app.py list
python app.py rename 1 "New name"
python app.py disable 2
python app.py enable 2
python app.py set-range 2 --min 0 --max 100 --unit minutes
python app.py set-range 2 --clear
python app.py target 2 60
python app.py target 2 --clear
python app.py remove 1
```

* `rename` changes the name everywhere, including all stored history and summaries.
* `disable` keeps the item and its history, but `record` stops asking about it. `enable` undoes it.
* An item with an amount range (`--min` and `--max`) is also asked for an amount in `record`.
  The amount must be inside the range. Press Enter to leave it empty.
  Items without a range are not asked for an amount.
* A **target** is a daily goal. For an item with an amount range it is an amount (in its unit);
  for any other item it is a percent (1-100). A range and a target can never contradict each other.

### Record & View

```bash
python app.py record
python app.py record --date 2026-12-03
python app.py record --date 2026-12-03 --note "Short note for the day"
python app.py summary
python app.py summary --date 2026-12-03
python app.py week
python app.py week --date 2026-12-03
```

* `record` asks about every **enabled** item. Entries of disabled items and the note of the day are kept
  when a day is recorded again.
* `--note` is optional (up to 500 characters).

### Notes

```bash
python app.py note "Felt tired"                       # note for today (the day must be recorded)
python app.py note --date 2026-12-03 "New text"       # replace the note
python app.py note --date 2026-12-03 --append "More"  # add to the note
python app.py note --date 2026-12-03 --clear          # remove the note
```

### Progress Table & Daily Recap

```bash
python app.py table
python app.py table --date 2026-12-03 --days 10
python app.py table --recorded-only
python app.py recap
python app.py recap --date 2026-12-03
```

* `table` prints one row per date (oldest first) and one column per item, showing the percent done.
  The default is the last 7 calendar days; `-` means nothing was recorded.
  `--recorded-only` shows the last recorded dates instead of calendar days.
* `recap` shows the progress values, amounts and the note for one date.

### Filters and Display Mode

`summary`, `week`, `table`, `recap` and `report` accept:

```bash
python app.py summary --items 1 3
python app.py week --enabled-only
python app.py table --items 2 --enabled-only
python app.py recap --mode compact
```

* `--items ID [ID ...]` includes only the selected items.
* `--enabled-only` leaves out disabled items (history of disabled items is shown by default).
* `--mode detailed|compact` overrides the saved display mode (not available for `report`).

### Report File

```bash
python app.py report
python app.py report --from 2026-12-01 --to 2026-12-07
python app.py report --from 2026-12-01 --to 2026-12-07 --out week.json --items 1 2
```

Saves a structured JSON file with the range, filters, overall average (best and worst day),
statistics per item (average percent, status counts, amount totals) and every recorded day with its entries and note.
Without `--from` the range is the saved default length (`range_days`) ending at `--to` (default: today).
Without `--out` the file is named `report_<from>_<to>.json`.

### Targets in the Summaries

```bash
python app.py summary --date 2026-12-03
python app.py week --date 2026-12-03
```

When an item has a target, the daily summary and recap show how far each entry got
(`target: 45/60 minutes - 75%`, or `met`) and `Targets met: 2 of 3`.
The weekly summary adds a `Targets` block: the average against the target and on how many days it was met.
A skipped day counts as 0 for an amount target; an empty amount is shown as "no amount recorded" and is not counted.

### Compare Two Ranges

```bash
python app.py compare --a 2026-12-01 2026-12-07 --b 2026-12-08 2026-12-14
python app.py compare --last 7
python app.py compare --last 7 --items 1 2
```

Prints, per item and overall, the average progress in range A and range B and the change (**B minus A**,
in percentage points, with up / down / same), plus the change of the amount averages.
`--last N` compares the last N days with the N days before. Without any option the number of days is `range_days`.

### Missing Entries

```bash
python app.py missing
python app.py missing --from 2026-12-01 --to 2026-12-14
python app.py missing --from 2026-12-01 --to 2026-12-14 --ranges
```

Lists the dates in the range that have no recorded entry. Dates after today are not counted.
With `--items`, a date counts as recorded only if one of those items has an entry. `--ranges` groups consecutive dates.

### Trends

```bash
python app.py trend
python app.py trend --date 2026-12-11 --window 7 --threshold 10
python app.py trend --explain --items 1
```

Tells, for every item, whether its progress is **improving**, **declining** or **stable**.
The rule: take the last N recorded values (`--window`, default 5), compare the average of the older half with the
average of the newer half (with an odd number of values the middle one is not used). A change of at least the
threshold (`--threshold`, default 5 points) is a trend; with fewer than 3 values the answer is "not enough data".
`--explain` shows, for each item, **which dates and values were used**, the two averages, the change and the decision.

### Snapshots

```bash
python app.py snapshot save before-cleanup
python app.py snapshot list
python app.py snapshot load before-cleanup
python app.py snapshot delete before-cleanup
python app.py --snapshot-dir my_snapshots snapshot list
```

A snapshot is a named copy of all the data. Snapshots are saved in the folder `<data file name>_snapshots`.
Loading one replaces the current data, but first saves the current data as the snapshot `autosave-before-load`,
so a load can be undone. A broken snapshot is refused and nothing is changed. Names may use letters, digits, `-` and `_`.

### Export

```bash
python app.py export --from 2026-12-01 --to 2026-12-07 --out week1
python app.py export --from 2026-12-01 --to 2026-12-07 --out week1 --items 1 2 --overwrite
```

Creates one folder with `report.json` (the report), `summary.txt` (the same, readable),
`data_slice.json` (the raw data of the range, a normal data file that `--data-file` can open) and `manifest.json`
(what is inside, with checksums). A folder that already has files is refused unless `--overwrite` is given.

### Window (no typing)

```bash
python app.py gui
```

Opens a window with three tabs: **Items** (add, rename, enable/disable, range, target, remove),
**Record a day** (choose a date, set the status, percent, amount and note of every item, save) and
**Summaries** (daily summary, recap, week, table, trends with explanation, missing dates, compare).
It uses the same data file and shows the same text as the commands.

### Settings

```bash
python app.py config
python app.py config set range_days 14
python app.py config set display_mode compact
python app.py config reset
```

* `range_days` (1-366, default 7): default number of days for `table` and `report`.
* `display_mode` (`detailed` or `compact`, default `detailed`): how results are printed.
* Settings are stored in `app_config.json` next to the data file, so they stay between runs.
  Use `--config-file other.json` to choose another file.

### Custom Data File

```bash
python app.py --data-file custom.json add "Item 1"
python app.py --data-file custom.json list
python app.py --data-file custom.json record
python app.py --data-file custom.json summary
```

`--config-file` chooses the settings file and `--snapshot-dir` the snapshot folder.

## 6. Run Tests

```bash
pytest
pytest -v
pytest test_app.py
pytest test_app_week2.py
pytest test_app_week2_more.py
pytest test_week3_features.py
pytest test_week3_snapshots_export.py
pytest test_week3_ui.py
```

The tests of the window (`test_week3_ui.py`) open a hidden window; they are skipped automatically when
Python has no `tkinter` or there is no screen.