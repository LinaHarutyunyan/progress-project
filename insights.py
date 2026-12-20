"""Week 3 analysis: targets, comparing two ranges, missing dates, trends.

Everything here is plain functions on plain data. Nothing prints and nothing
touches a file, so every rule can be tested on its own. app.py does the
printing and the file work.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

from common import AppError

EPSILON = 1e-9
MAX_RANGE_DAYS = 3660

TREND_MIN_POINTS = 3          # fewer values than this: "not enough data"
TREND_DEFAULT_WINDOW = 5      # how many recent values are looked at
TREND_MAX_WINDOW = 60
TREND_DEFAULT_THRESHOLD = 5.0  # change (in percentage points) needed to call it a trend


# ================================================================ targets (task 1)
#
# A target is the value an item should reach EVERY DAY:
#   * an item that records an amount (it has a range): the target is an amount, in its unit
#   * any other item: the target is a percent (1-100)

def target_metric(item) -> str:
    return "amount" if item.tracks_amount() else "percent"


def validate_target(item, value) -> float:
    """Check a target for this item and return it as a number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise AppError("The target must be a number.")
    if value <= 0:
        raise AppError("The target must be greater than 0.")
    if item.tracks_amount():
        if not item.min_amount <= value <= item.max_amount:
            raise AppError(f"Target {value:g} is outside the allowed amount range ({item.range_text()}).")
    elif value > 100:
        raise AppError("This item has no amount range, so its target is a percent (1-100).")
    return value


@dataclass(frozen=True)
class TargetProgress:
    """One entry measured against the item's target."""
    metric: str            # "amount" or "percent"
    target: float
    value: float | None    # None = nothing to compare (the amount was not recorded)

    @property
    def met(self):
        return None if self.value is None else self.value + EPSILON >= self.target

    @property
    def percent_of_target(self):
        return None if self.value is None else self.value / self.target * 100


def target_progress(item, entry) -> TargetProgress | None:
    """None when the item has no target (or no longer exists)."""
    if item is None or item.target is None:
        return None
    metric = target_metric(item)
    if metric == "percent":
        value = entry.percent
    elif entry.status == "skipped":
        value = 0.0          # a skipped day produced nothing
    else:
        value = entry.amount  # may be None: the amount was left empty
    return TargetProgress(metric, item.target, value)


def format_target(progress: TargetProgress, unit: str = "") -> str:
    suffix = "%" if progress.metric == "percent" else (f" {unit}" if unit else "")
    if progress.value is None:
        return f"target: ?/{progress.target:g}{suffix} - no amount recorded"
    ratio = progress.percent_of_target
    if progress.met:
        state = "met" if ratio < 100.5 else f"met ({ratio:.0f}%)"
    else:
        state = f"{ratio:.0f}%"
    return f"target: {progress.value:g}/{progress.target:g}{suffix} - {state}"


def target_counts(items_by_id: dict, record) -> tuple[int, int]:
    """(entries that met their target, entries that could be compared) for one day."""
    met = total = 0
    for e in record.entries:
        p = target_progress(items_by_id.get(e.item_id), e)
        if p is not None and p.value is not None:
            total += 1
            met += 1 if p.met else 0
    return met, total


def week_target_stats(items, records: dict, days: list, flt=None) -> list:
    """Target progress per item over some days (the week), for items that have a target."""
    stats = []
    for item in items:
        if item.target is None or (flt is not None and not flt.allows(item.id)):
            continue
        values, with_entry = [], 0
        for d in days:
            record = records.get(d)
            if record is None:
                continue
            for e in record.entries:
                if e.item_id == item.id:
                    with_entry += 1
                    p = target_progress(item, e)
                    if p.value is not None:
                        values.append(p.value)
        average = sum(values) / len(values) if values else None
        stats.append({
            "item_id": item.id,
            "name": item.name,
            "metric": target_metric(item),
            "target": item.target,
            "unit": item.unit,
            "days_with_entry": with_entry,
            "days_compared": len(values),
            "days_met": sum(1 for v in values if v + EPSILON >= item.target),
            "average_value": average,
            "percent_of_target": None if average is None else average / item.target * 100,
        })
    return stats


def format_week_target(stat: dict) -> str:
    suffix = "%" if stat["metric"] == "percent" else (f" {stat['unit']}" if stat["unit"] else "")
    if stat["days_with_entry"] == 0:
        return f"  {stat['name']:<25} target {stat['target']:g}{suffix}: no entries this week"
    if stat["days_compared"] == 0:
        return f"  {stat['name']:<25} target {stat['target']:g}{suffix}: no amounts recorded this week"
    line = (f"  {stat['name']:<25} avg {stat['average_value']:g}/{stat['target']:g}{suffix} "
            f"({stat['percent_of_target']:.0f}% of target), "
            f"met on {stat['days_met']} of {stat['days_compared']} days")
    skipped = stat["days_with_entry"] - stat["days_compared"]
    if skipped:
        line += f" ({skipped} without an amount not counted)"
    return line


# ================================================================ compare two ranges (task 2)

def _direction(change) -> str:
    if change is None:
        return "n/a"
    if abs(change) < EPSILON:
        return "same"
    return "up" if change > 0 else "down"


def _difference(a, b):
    return None if a is None or b is None else round(b - a, 2)


def compare_reports(report_a: dict, report_b: dict) -> dict:
    """Compare two reports (from build_report). Every change is B minus A."""
    items_a = {i["item_id"]: i for i in report_a["items"]}
    items_b = {i["item_id"]: i for i in report_b["items"]}
    rows = []
    for item_id in sorted(set(items_a) | set(items_b)):
        ia, ib = items_a.get(item_id), items_b.get(item_id)
        a_avg = ia["average_percent"] if ia else None
        b_avg = ib["average_percent"] if ib else None
        a_amount = ia["amount"]["average"] if ia and ia["amount"] else None
        b_amount = ib["amount"]["average"] if ib and ib["amount"] else None
        change = _difference(a_avg, b_avg)
        rows.append({
            "item_id": item_id,
            "name": (ib or ia)["name"],
            "unit": (ib or ia)["unit"],
            "a_days": ia["recorded_days"] if ia else 0,
            "b_days": ib["recorded_days"] if ib else 0,
            "a_average": a_avg,
            "b_average": b_avg,
            "change": change,
            "direction": _direction(change),
            "a_amount_average": a_amount,
            "b_amount_average": b_amount,
            "amount_change": _difference(a_amount, b_amount),
        })
    a_overall = report_a["overall"]["average_completion"]
    b_overall = report_b["overall"]["average_completion"]
    change = _difference(a_overall, b_overall)
    return {
        "a": report_a["range"],
        "b": report_b["range"],
        "items": rows,
        "overall": {"a_average": a_overall, "b_average": b_overall,
                    "change": change, "direction": _direction(change)},
    }


def _percent_text(value) -> str:
    return "-" if value is None else f"{value:.0f}%"


def _change_text(change, direction) -> str:
    return "n/a" if change is None else f"{change:+.1f} {direction}"


def _table(rows: list, right: tuple = (1, 2, 3)) -> list:
    """Plain-text table: the first row is the header, `right` = columns to right-align."""
    widths = [max(len(r[c]) for r in rows) for c in range(len(rows[0]))]
    lines = []
    for index, row in enumerate(rows):
        cells = [text.rjust(widths[c]) if c in right else text.ljust(widths[c])
                 for c, text in enumerate(row)]
        lines.append("  ".join(cells).rstrip())
        if index == 0:
            lines.append("  ".join("-" * w for w in widths))
    return lines


def _recorded_days_text(n: int) -> str:
    return f"{n} recorded day" + ("" if n == 1 else "s")


def format_comparison(result: dict) -> str:
    a, b = result["a"], result["b"]
    lines = [
        "Comparison of two ranges (change = B minus A, in percentage points)",
        f"  A: {a['from']} to {a['to']} - {_recorded_days_text(a['recorded_days'])}",
        f"  B: {b['from']} to {b['to']} - {_recorded_days_text(b['recorded_days'])}",
        "",
    ]
    rows = [("Item", "A average", "B average", "Change")]
    for r in result["items"]:
        rows.append((r["name"], _percent_text(r["a_average"]), _percent_text(r["b_average"]),
                     _change_text(r["change"], r["direction"])))
    o = result["overall"]
    rows.append(("Overall completion", _percent_text(o["a_average"]), _percent_text(o["b_average"]),
                 _change_text(o["change"], o["direction"])))
    lines += _table(rows)
    amounts = [r for r in result["items"] if r["a_amount_average"] is not None or r["b_amount_average"] is not None]
    if amounts:
        lines += ["", "Amount averages per recorded day:"]
        for r in amounts:
            unit = f" {r['unit']}" if r["unit"] else ""
            first = "-" if r["a_amount_average"] is None else f"{r['a_amount_average']:g}"
            second = "-" if r["b_amount_average"] is None else f"{r['b_amount_average']:g}"
            change = "" if r["amount_change"] is None else f" ({r['amount_change']:+g})"
            lines.append(f"  {r['name']}: {first} -> {second}{unit}{change}")
    if o["change"] is None:
        lines += ["", "Overall change: cannot be calculated (one of the ranges has no data)."]
    else:
        lines += ["", f"Overall change: {o['change']:+.1f} percentage points ({o['direction']})."]
    return "\n".join(lines)


# ================================================================ missing entries (task 3)

def check_range(start: str, end: str) -> int:
    """Number of days in start..end (inclusive). Raises AppError for a bad range."""
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first > last:
        raise AppError("The start date is after the end date.")
    span = (last - first).days + 1
    if span > MAX_RANGE_DAYS:
        raise AppError(f"The range is too long ({span} days, maximum {MAX_RANGE_DAYS}).")
    return span


def find_missing_dates(records: dict, start: str, end: str, flt=None, today: date | None = None) -> dict:
    """Which dates in start..end have no recorded entry?

    With a filter, a date counts as recorded only if it has an entry for an allowed item.
    Dates after `today` are not counted (nobody can record them yet).
    """
    span = check_range(start, end)
    today = today or date.today()
    first = date.fromisoformat(start)
    last = min(date.fromisoformat(end), today)
    missing, checked = [], 0
    day = first
    while day <= last:
        key = day.isoformat()
        record = records.get(key)
        has_entry = record is not None and any(
            flt is None or flt.allows(e.item_id) for e in record.entries)
        checked += 1
        if not has_entry:
            missing.append(key)
        day += timedelta(days=1)
    return {
        "from": start, "to": end, "days": span,
        "checked_days": checked,
        "future_days": span - checked,
        "missing": missing,
        "recorded_days": checked - len(missing),
    }


def group_consecutive(dates: list) -> list:
    """['2026-12-01','2026-12-02','2026-12-05'] -> [(first, last, count), ...]"""
    groups = []
    for key in dates:
        day = date.fromisoformat(key)
        if groups and (day - groups[-1][1]).days == 1:
            groups[-1][1], groups[-1][2] = day, groups[-1][2] + 1
        else:
            groups.append([day, day, 1])
    return [(a.isoformat(), b.isoformat(), n) for a, b, n in groups]


def format_missing(result: dict, ranges: bool = False, filter_text: str = "") -> str:
    lines = [f"Missing entries - {result['from']} to {result['to']} ({result['days']} days)"]
    if filter_text:
        lines.append(f"Filter: {filter_text} (a date counts as recorded only if it has one of these items)")
    if result["future_days"]:
        lines.append(f"({result['future_days']} days after today are not counted)")
    if result["checked_days"] == 0:
        lines.append("Nothing to check: the whole range is in the future.")
        return "\n".join(lines)
    if not result["missing"]:
        lines.append("No missing dates: every day has a recorded entry.")
    elif ranges:
        for first, last, count in group_consecutive(result["missing"]):
            lines.append(f"  {first}" if count == 1 else f"  {first} .. {last} ({count} days)")
    else:
        for key in result["missing"]:
            lines.append(f"  {key} ({date.fromisoformat(key).strftime('%a')})")
    checked, missing = result["checked_days"], len(result["missing"])
    lines.append(f"Missing: {missing} of {checked} days ({missing / checked * 100:.0f}%). "
                 f"Recorded: {result['recorded_days']}.")
    return "\n".join(lines)


# ================================================================ trends (tasks 4 and 5)
#
# The rule (kept simple so it can be explained):
#   1. take the last N recorded progress values of the item (percent, oldest first)
#   2. older half = the first half of them, newer half = the last half
#      (with an odd number of values the one in the middle is not used)
#   3. change = average(newer half) - average(older half)
#   4. change >= +threshold -> improving, change <= -threshold -> declining, otherwise stable

def validate_trend_options(window, threshold) -> tuple[int, float]:
    if isinstance(window, bool) or not isinstance(window, int) or not TREND_MIN_POINTS <= window <= TREND_MAX_WINDOW:
        raise AppError(f"The window must be a whole number from {TREND_MIN_POINTS} to {TREND_MAX_WINDOW}.")
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) \
            or not math.isfinite(threshold) or not 0 <= threshold <= 100:
        raise AppError("The threshold must be a number from 0 to 100.")
    return window, float(threshold)


@dataclass
class TrendResult:
    label: str                       # improving / declining / stable / not enough data
    points: list = field(default_factory=list)   # [(date, percent)] - the values used, oldest first
    older: list = field(default_factory=list)
    newer: list = field(default_factory=list)
    ignored: list = field(default_factory=list)  # the middle value, if there is one
    older_average: float | None = None
    newer_average: float | None = None
    change: float | None = None
    threshold: float = TREND_DEFAULT_THRESHOLD


def _average(points: list) -> float:
    return sum(p for _, p in points) / len(points)


def analyze_trend(points: list, threshold: float = TREND_DEFAULT_THRESHOLD) -> TrendResult:
    """points = [(date, percent), ...] oldest first."""
    points = list(points)
    result = TrendResult("not enough data", points=points, threshold=float(threshold))
    n = len(points)
    if n < TREND_MIN_POINTS:
        return result
    half = n // 2
    result.older, result.newer = points[:half], points[n - half:]
    result.ignored = points[half:n - half]
    result.older_average, result.newer_average = _average(result.older), _average(result.newer)
    result.change = result.newer_average - result.older_average
    if result.change > EPSILON and result.change >= threshold - EPSILON:
        result.label = "improving"
    elif result.change < -EPSILON and result.change <= -threshold + EPSILON:
        result.label = "declining"
    else:
        result.label = "stable"
    return result


def collect_trend_points(items, records: dict, end: str, window: int) -> dict:
    """{item_id: [(date, percent)]} - the last `window` recorded values on or before `end`."""
    points = {item.id: [] for item in items}
    for day in sorted((d for d in records if d <= end), reverse=True):
        for e in records[day].entries:
            if e.item_id in points and len(points[e.item_id]) < window:
                points[e.item_id].append((day, e.percent))
        if all(len(v) >= window for v in points.values()):
            break
    return {item_id: list(reversed(values)) for item_id, values in points.items()}


def trends_for_items(items, records: dict, end: str, window: int = TREND_DEFAULT_WINDOW,
                     threshold: float = TREND_DEFAULT_THRESHOLD, flt=None) -> list:
    """[(item, TrendResult)] for every current item the filter allows."""
    window, threshold = validate_trend_options(window, threshold)
    chosen = [i for i in items if flt is None or flt.allows(i.id)]
    points = collect_trend_points(chosen, records, end, window)
    return [(item, analyze_trend(points[item.id], threshold)) for item in chosen]


def _values_text(points: list) -> str:
    return ", ".join(f"{d} {p:g}%" for d, p in points)


def explain_trend(name: str, result: TrendResult) -> list:
    """Lines that show which values caused the decision."""
    if result.label == "not enough data":
        found = _values_text(result.points) or "none"
        return [f"{name}: not enough data",
                f"  values found: {found}",
                f"  at least {TREND_MIN_POINTS} recorded values are needed to see a trend"]
    t = result.threshold
    lines = [
        f"{name}: {result.label}",
        f"  values used (the last {len(result.points)} recorded): {_values_text(result.points)}",
        f"  older half:  {_values_text(result.older)} -> average {result.older_average:.1f}%",
        f"  newer half:  {_values_text(result.newer)} -> average {result.newer_average:.1f}%",
    ]
    if result.ignored:
        lines.append(f"  not used (middle value): {_values_text(result.ignored)}")
    lines.append(f"  change = newer average - older average = {result.change:+.1f} points")
    lines.append(f"  rule: improving if the change is at least +{t:g}, "
                 f"declining if it is at most -{t:g}, otherwise stable")
    if result.label == "improving":
        lines.append(f"  decision: {result.change:+.1f} >= +{t:g}, so the trend is improving")
    elif result.label == "declining":
        lines.append(f"  decision: {result.change:+.1f} <= -{t:g}, so the trend is declining")
    else:
        lines.append(f"  decision: {result.change:+.1f} is between -{t:g} and +{t:g}, so the trend is stable")
    return lines


def format_trends(rows: list, explain: bool = False, end: str = "", window: int = 0,
                  threshold: float = 0, filter_text: str = "") -> str:
    """rows = [(item, TrendResult)]"""
    lines = [f"Trends up to {end} (last {window} recorded values per item, threshold {threshold:g} points)"]
    if filter_text:
        lines.append(f"Filter: {filter_text}")
    if not rows:
        lines.append("No items to show.")
        return "\n".join(lines)
    table = [("Item", "Trend", "Change", "Recent values")]
    for item, r in rows:
        change = "-" if r.change is None else f"{r.change:+.1f}"
        recent = ", ".join(f"{p:g}" for _, p in r.points) or "-"
        table.append((item.name, r.label, change, recent))
    lines += _table(table, right=(2,))
    if explain:
        lines += ["", "How each decision was made:"]
        for item, r in rows:
            lines += [""] + explain_trend(item.name, r)
    else:
        lines += ["", "Add --explain to see which values caused each decision."]
    return "\n".join(lines)