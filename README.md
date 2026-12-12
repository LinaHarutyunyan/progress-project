# Project

**Keywords:** `cli`, `status-percentages`, `json-history`

## Prerequisites

* Python 3.10+
* `pip`
* `pytest`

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
python app.py list
python app.py rename 1 "New name"
python app.py disable 2
python app.py enable 2
python app.py set-range 2 --min 0 --max 100 --unit minutes
python app.py set-range 2 --clear
python app.py remove 1
```

* `rename` changes the name everywhere, including all stored history and summaries.
* `disable` keeps the item and its history, but `record` stops asking about it. `enable` undoes it.
* An item with an amount range (`--min` and `--max`) is also asked for an amount in `record`.
  The amount must be inside the range. Press Enter to leave it empty.
  Items without a range are not asked for an amount.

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

## 6. Run Tests

```bash
pytest
pytest -v
pytest test_app.py
pytest test_app_week2.py
pytest test_app_week2_more.py
```