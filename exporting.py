"""Export: one folder with a summary report and the raw data for a date range.

The folder contains:
  data_slice.json  the raw data for the range (a normal data file: it can be opened with --data-file)
  report.json      the structured summary report for the range
  summary.txt      the same report as readable text
  manifest.json    what is in the folder (sizes and checksums); written last
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from common import AppError, write_json_atomic, write_text_atomic

EXPORT_FILES = ("data_slice.json", "report.json", "summary.txt", "manifest.json")
EXPORT_VERSION = 1


def slice_raw(raw: dict, start: str, end: str, allows=None) -> dict:
    """The part of the raw data (Store.to_raw) that is inside start..end.

    `allows(item_id)` limits items and entries (None = everything). A day that has no allowed
    entry left is left out. The result is a normal data file.
    """
    keep = (lambda item_id: True) if allows is None else allows
    records = {}
    for day in sorted(raw["records"]):
        if start <= day <= end:
            record = raw["records"][day]
            entries = [e for e in record["entries"] if keep(e["item_id"])]
            if entries:
                records[day] = {**record, "entries": entries}
    return {
        "version": raw.get("version"),
        "next_id": raw["next_id"],
        "items": [i for i in raw["items"] if keep(i["id"])],
        "records": records,
        "slice": {"from": start, "to": end, "filtered": allows is not None},
    }


def render_summary_text(report: dict) -> str:
    """The report as readable text."""
    r = report["range"]
    o = report["overall"]
    lines = [
        "Progress report",
        f"Range: {r['from']} to {r['to']} ({r['days']} days, {r['recorded_days']} with a record)",
        f"Generated on: {report['generated_on']}",
    ]
    f = report["filters"]
    if f["items"] is not None or f["enabled_only"]:
        parts = []
        if f["items"] is not None:
            parts.append("items " + ", ".join(str(i) for i in f["items"]))
        if f["enabled_only"]:
            parts.append("enabled items only")
        lines.append("Filter: " + "; ".join(parts))
    lines.append("")
    if o["average_completion"] is None:
        lines.append("Overall: no data in this range.")
    else:
        lines.append(f"Overall average completion: {o['average_completion']:.1f}%")
        lines.append(f"Best day:  {o['best_day']['date']} ({o['best_day']['completion']:.1f}%)")
        lines.append(f"Worst day: {o['worst_day']['date']} ({o['worst_day']['completion']:.1f}%)")
    lines += ["", "Items:"]
    for i in report["items"]:
        state = "removed" if i["removed"] else ("enabled" if i["enabled"] else "disabled")
        avg = "no data" if i["average_percent"] is None else f"average {i['average_percent']:.1f}%"
        c = i["status_counts"]
        line = (f"  {i['name']} ({state}): {avg}, recorded {i['recorded_days']} days "
                f"[completed {c['completed']}, in progress {c['in_progress']}, skipped {c['skipped']}]")
        if i["amount"]:
            unit = f" {i['unit']}" if i["unit"] else ""
            line += f", amount total {i['amount']['total']:g}{unit} (average {i['amount']['average']:g})"
        lines.append(line)
    lines += ["", "Days:"]
    for d in report["days"]:
        completion = "-" if d["completion"] is None else f"{d['completion']:.1f}%"
        line = f"  {d['date']}  completion {completion}"
        if d["note"]:
            line += f"  note: {d['note']}"
        lines.append(line)
    if not report["days"]:
        lines.append("  (no recorded days)")
    return "\n".join(lines) + "\n"


def write_export(folder, report: dict, data_slice: dict, overwrite: bool = False,
                 protected=(), now: datetime | None = None) -> dict:
    """Write the export folder and return the manifest.

    Refuses to touch a folder that already has files unless overwrite=True (then only the
    four export files are replaced). `protected` = files that must never be replaced.
    """
    folder = Path(folder)
    if folder.exists():
        if not folder.is_dir():
            raise AppError(f"'{folder}' is a file, not a folder.")
        if any(folder.iterdir()) and not overwrite:
            raise AppError(f"The folder '{folder}' already has files. "
                           f"Use --overwrite to replace the export files in it, or choose another folder.")
    protected = {Path(p).resolve() for p in protected}
    for name in EXPORT_FILES:
        if (folder / name).resolve() in protected:
            raise AppError("The export would replace the data or config file. Choose another folder.")
    folder.mkdir(parents=True, exist_ok=True)

    written = {}

    def put_json(name, data):
        written[name] = write_text_atomic(folder / name, json.dumps(data, indent=2, ensure_ascii=False))

    put_json("data_slice.json", data_slice)
    put_json("report.json", report)
    written["summary.txt"] = write_text_atomic(folder / "summary.txt", render_summary_text(report))

    manifest = {
        "export_version": EXPORT_VERSION,
        "created_at": (now or datetime.now()).isoformat(timespec="seconds"),
        "range": report["range"],
        "filters": report["filters"],
        "counts": {
            "items": len(data_slice["items"]),
            "days": len(data_slice["records"]),
            "entries": sum(len(r["entries"]) for r in data_slice["records"].values()),
        },
        "files": {name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                  for name, data in written.items()},
    }
    write_json_atomic(folder / "manifest.json", manifest)  # last: a folder with a manifest is complete
    return manifest