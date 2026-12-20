"""Small helpers shared by app.py and the other modules.

This file imports nothing else from the project, so every module can use it.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path


class AppError(Exception):
    """Raised for any user-facing error (bad input, missing item, ...)."""


def parse_date(text: str) -> str:
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise AppError(f"Invalid date '{text}'. Use the format YYYY-MM-DD.")


def _write_atomic(path, write_to_file) -> None:
    """Write to a temp file, then swap it in: a crash can never leave a half-written file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            write_to_file(f)
        # mkstemp makes the file private (owner only); give it the permissions a normal new file gets
        mask = os.umask(0)
        os.umask(mask)
        os.chmod(tmp, 0o666 & ~mask)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def write_text_atomic(path, text: str) -> bytes:
    """Write text as UTF-8 exactly as given (no newline translation). Returns the bytes written."""
    data = text.encode("utf-8")
    _write_atomic(path, lambda f: f.write(data))
    return data


def write_json_atomic(path, data) -> None:
    write_text_atomic(path, json.dumps(data, indent=2, ensure_ascii=False))