"""JSON persistence. Knows nothing about items or records."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

DEFAULT_DATA_FILE = Path(__file__).parent / "data.json"
SCHEMA_VERSION = 1


class StorageError(Exception):
    """Raised when the data file cannot be read or is malformed."""


def empty_data() -> dict:
    """The shape of a brand-new data file."""
    return {"version": SCHEMA_VERSION, "next_id": 1, "items": [], "records": {}}


def load(path: str | os.PathLike = DEFAULT_DATA_FILE) -> dict:
    """Load all data. A missing or empty file yields a fresh data structure."""
    path = Path(path)
    if not path.exists() or path.read_text(encoding="utf-8").strip() == "":
        return empty_data()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise StorageError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise StorageError(f"{path} must contain a JSON object.")
    # fill in any missing top-level keys so callers can rely on them
    for key, default in empty_data().items():
        data.setdefault(key, default)
    return data


def save(data: dict, path: str | os.PathLike = DEFAULT_DATA_FILE) -> None:
    """Write atomically so a crash can't leave a half-written file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise