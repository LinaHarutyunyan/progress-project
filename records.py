"""Daily record sessions: date + status of each item."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum


class Status(str, Enum):
    PENDING = "pending"          # not recorded yet
    COMPLETED = "completed"
    SKIPPED = "skipped"
    IN_PROGRESS = "in_progress"  # carries a percentage


@dataclass
class RecordEntry:
    """Status of one item in one record.

    Progress rules, enforced here so all data is consistent:
      COMPLETED -> 100;  SKIPPED / PENDING -> 0;
      IN_PROGRESS -> integer 0..100.
    """

    item_id: int
    status: Status = Status.PENDING
    progress: int = 0

    def __post_init__(self) -> None:
        self.status = Status(self.status)
        if self.status is Status.COMPLETED:
            self.progress = 100
        elif self.status in (Status.SKIPPED, Status.PENDING):
            self.progress = 0
        else:
            if isinstance(self.progress, bool) or not isinstance(self.progress, int):
                raise ValueError("Progress must be an integer.")
            if not 0 <= self.progress <= 100:
                raise ValueError("Progress must be between 0 and 100.")

    def to_dict(self) -> dict:
        return {
            "item_id": self.item_id,
            "status": self.status.value,
            "progress": self.progress,
        }

    @classmethod
    def from_dict(cls, raw: dict) -> "RecordEntry":
        return cls(raw["item_id"], Status(raw["status"]), raw.get("progress", 0))


@dataclass
class Record:
    """One day's record session."""

    date: date
    entries: dict[int, RecordEntry] = field(default_factory=dict)

    def set_status(self, item_id: int, status: Status, progress: int = 0) -> RecordEntry:
        entry = RecordEntry(item_id, status, progress)
        self.entries[item_id] = entry
        return entry

    def get(self, item_id: int) -> RecordEntry:
        """Entry for an item; PENDING if it hasn't been recorded."""
        return self.entries.get(item_id, RecordEntry(item_id))

    def to_dict(self) -> dict:
        return {
            "date": self.date.isoformat(),
            "entries": [e.to_dict() for e in self.entries.values()],
        }

    @classmethod
    def from_dict(cls, raw: dict) -> "Record":
        entries = [RecordEntry.from_dict(e) for e in raw.get("entries", [])]
        return cls(date.fromisoformat(raw["date"]), {e.item_id: e for e in entries})


def get_record(data: dict, day: date) -> Record:
    """The stored record for `day`, or a new empty one."""
    raw = data["records"].get(day.isoformat())
    return Record.from_dict(raw) if raw else Record(day)


def put_record(data: dict, record: Record) -> None:
    """Store a record in `data` (caller saves)."""
    data["records"][record.date.isoformat()] = record.to_dict()