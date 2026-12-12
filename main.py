"""Command-line entry point (add/list/remove).

    python main.py add "Item A"
    python main.py list
    python main.py remove 1
"""
from __future__ import annotations

import argparse
import sys

import items
import storage
from items import ItemError
from storage import StorageError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="main.py", description="Item status tool.")
    parser.add_argument(
        "--data-file",
        default=str(storage.DEFAULT_DATA_FILE),
        help="path to the JSON data file (default: %(default)s)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="add an item")
    p_add.add_argument("name", nargs="+", help="item name (quotes optional)")

    sub.add_parser("list", help="list all items")

    p_rm = sub.add_parser("remove", help="remove an item by id")
    p_rm.add_argument("id", type=int, help="id shown by 'list'")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        data = storage.load(args.data_file)

        if args.command == "add":
            a = items.add_item(data, " ".join(args.name))
            storage.save(data, args.data_file)
            print(f"Added [{a.id}] {a.name}")

        elif args.command == "list":
            rows = items.list_items(data)
            if not rows:
                print('No items yet. Add one with: python main.py add "Item A"')
            else:
                print(f"{'ID':>4}  Item")
                for a in rows:
                    print(f"{a.id:>4}  {a.name}")

        elif args.command == "remove":
            a = items.remove_item(data, args.id)
            storage.save(data, args.data_file)
            print(f"Removed [{a.id}] {a.name}")

    except (ItemError, StorageError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())