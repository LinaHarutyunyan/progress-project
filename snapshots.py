"""Named snapshots: save the whole data state under a name and load it back later.

A snapshot is one small JSON file in a folder next to the data file. This module only
handles the snapshot files; app.py decides what the data is and how it is loaded.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from common import AppError, write_json_atomic

AUTOSAVE_NAME = "autosave-before-load"   # made automatically before every load
NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}")
# names Windows does not allow for files
RESERVED_NAMES = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}
SNAPSHOT_VERSION = 1


def default_directory(data_path) -> Path:
    """store.json -> store_snapshots/ (next to the data file)."""
    data_path = Path(data_path)
    return data_path.with_name(f"{data_path.stem}_snapshots")


def validate_name(name) -> str:
    name = str(name).strip()
    if not NAME_PATTERN.fullmatch(name):
        raise AppError("A snapshot name may only use letters, digits, '-' and '_' "
                       "(1-40 characters, starting with a letter or digit).")
    if name.lower() in RESERVED_NAMES:
        raise AppError(f"'{name}' cannot be used as a snapshot name.")
    return name


def _file(directory, name: str) -> Path:
    # lower case: 'Before' and 'before' are the same snapshot, also on Windows
    return Path(directory) / f"{name.lower()}.json"


def save_snapshot(directory, name: str, raw_data: dict, overwrite: bool = False, now: datetime | None = None) -> Path:
    name = validate_name(name)
    target = _file(directory, name)
    if target.exists() and not overwrite:
        raise AppError(f"A snapshot named '{name}' already exists. "
                       f"Use --overwrite to replace it, or choose another name.")
    write_json_atomic(target, {
        "snapshot_version": SNAPSHOT_VERSION,
        "name": name,
        "saved_at": (now or datetime.now()).isoformat(timespec="seconds"),
        "data": raw_data,
    })
    return target


def read_snapshot(directory, name: str) -> dict:
    """The snapshot as {"name", "saved_at", "data"}. Raises AppError if it is missing or broken."""
    name = validate_name(name)
    target = _file(directory, name)
    if not target.exists():
        raise AppError(f"No snapshot named '{name}'. See the saved ones with: snapshot list")
    try:
        snapshot = json.loads(target.read_text(encoding="utf-8-sig"))
        if not isinstance(snapshot, dict) or not isinstance(snapshot["data"], dict):
            raise TypeError("the data part is missing")
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise AppError(f"Snapshot '{name}' is corrupted: {exc}")
    return snapshot


def list_snapshots(directory) -> list:
    """[{"name", "saved_at", "items", "days"}], oldest first. Broken files get an "error"."""
    directory = Path(directory)
    rows = []
    if not directory.is_dir():
        return rows
    for file in sorted(directory.glob("*.json")):
        try:
            snapshot = json.loads(file.read_text(encoding="utf-8-sig"))
            data = snapshot["data"]
            rows.append({"name": snapshot.get("name", file.stem), "saved_at": snapshot.get("saved_at", ""),
                         "items": len(data["items"]), "days": len(data["records"])})
        except (OSError, json.JSONDecodeError, KeyError, TypeError, AttributeError):
            rows.append({"name": file.stem, "saved_at": "", "error": "unreadable"})
    return sorted(rows, key=lambda r: (r["saved_at"], r["name"].lower()))


def delete_snapshot(directory, name: str) -> None:
    name = validate_name(name)
    target = _file(directory, name)
    if not target.exists():
        raise AppError(f"No snapshot named '{name}'. See the saved ones with: snapshot list")
    target.unlink()


def format_snapshot_list(rows: list) -> str:
    if not rows:
        return "No snapshots yet. Save one with: snapshot save NAME"
    width = max(len(r["name"]) for r in rows + [{"name": "Name"}])
    lines = [f"{'Name':<{width}}  {'Saved at':<19}  Items  Days", f"{'-' * width}  {'-' * 19}  -----  ----"]
    for r in rows:
        if "error" in r:
            lines.append(f"{r['name']:<{width}}  {'(unreadable file)':<19}")
        else:
            lines.append(f"{r['name']:<{width}}  {r['saved_at'].replace('T', ' '):<19}  {r['items']:>5}  {r['days']:>4}")
    return "\n".join(lines)