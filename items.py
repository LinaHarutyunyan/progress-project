"""Items: the data structure plus add / list / remove operations.

The functions here work on the `data` dict produced by `storage.load()` and
modify it in place; the caller decides when to call `storage.save()`.
"""
from __future__ import annotations

from dataclasses import dataclass


class ItemError(Exception):
    """Raised for invalid item operations (empty/duplicate name, bad id)."""


@dataclass(frozen=True)
class Item:
    """A trackable item. `id` is unique and never reused."""

    id: int
    name: str

    def __post_init__(self) -> None:
        if isinstance(self.id, bool) or not isinstance(self.id, int) or self.id < 1:
            raise ValueError("Item id must be a positive integer.")
        if not self.name or not self.name.strip():
            raise ValueError("Item name cannot be empty.")
        object.__setattr__(self, "name", self.name.strip())

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name}

    @classmethod
    def from_dict(cls, raw: dict) -> "Item":
        return cls(id=raw["id"], name=raw["name"])


def add_item(data: dict, name: str) -> Item:
    name = (name or "").strip()
    if not name:
        raise ItemError("Item name cannot be empty.")
    if any(a["name"].lower() == name.lower() for a in data["items"]):
        raise ItemError(f"Item '{name}' already exists.")
    item = Item(id=data["next_id"], name=name)
    data["items"].append(item.to_dict())
    data["next_id"] += 1  # only ever grows, so ids are never reused
    return item


def list_items(data: dict) -> list[Item]:
    return sorted((Item.from_dict(a) for a in data["items"]), key=lambda a: a.id)


def remove_item(data: dict, item_id: int) -> Item:
    """Remove an item. Past record entries are kept as history."""
    for i, raw in enumerate(data["items"]):
        if raw["id"] == item_id:
            data["items"].pop(i)
            return Item.from_dict(raw)
    raise ItemError(f"No item with id {item_id}.")