import pytest

import items
from items import Item, ItemError
from storage import empty_data


def test_item_strips_name_and_round_trips():
    a = Item(1, "  Item B ")
    assert a.name == "Item B"
    assert Item.from_dict(a.to_dict()) == a


@pytest.mark.parametrize("id_,name", [(0, "x"), (-1, "x"), (True, "x"), (1, ""), (1, "  ")])
def test_item_validation(id_, name):
    with pytest.raises(ValueError):
        Item(id_, name)


def test_add_assigns_sequential_unique_ids():
    data = empty_data()
    a = items.add_item(data, "Item A")
    b = items.add_item(data, "Item B")
    assert (a.id, b.id) == (1, 2)


def test_ids_never_reused_after_remove():
    data = empty_data()
    items.add_item(data, "A")
    items.add_item(data, "B")
    items.remove_item(data, 2)
    assert items.add_item(data, "C").id == 3


@pytest.mark.parametrize("name", ["", "   ", None])
def test_add_rejects_empty(name):
    with pytest.raises(ItemError):
        items.add_item(empty_data(), name)


def test_add_rejects_duplicate_ignoring_case():
    data = empty_data()
    items.add_item(data, "Item A")
    with pytest.raises(ItemError):
        items.add_item(data, " item a ")


def test_list_sorted_by_id():
    data = empty_data()
    for n in ["C", "A", "B"]:
        items.add_item(data, n)
    assert [a.id for a in items.list_items(data)] == [1, 2, 3]


def test_remove_returns_item_and_missing_raises():
    data = empty_data()
    items.add_item(data, "Item A")
    assert items.remove_item(data, 1).name == "Item A"
    assert items.list_items(data) == []
    with pytest.raises(ItemError):
        items.remove_item(data, 1)


def test_cli_add_list_remove_flow(tmp_path, capsys):
    import main

    f = str(tmp_path / "d.json")
    assert main.main(["--data-file", f, "add", "Item", "A"]) == 0
    assert main.main(["--data-file", f, "add", "Item B"]) == 0
    capsys.readouterr()
    main.main(["--data-file", f, "list"])
    out = capsys.readouterr().out
    assert "Item A" in out and "Item B" in out
    assert main.main(["--data-file", f, "remove", "1"]) == 0
    capsys.readouterr()
    main.main(["--data-file", f, "list"])
    assert "Item A" not in capsys.readouterr().out


def test_cli_errors_exit_1(tmp_path, capsys):
    import main

    f = str(tmp_path / "d.json")
    main.main(["--data-file", f, "add", "Item B"])
    assert main.main(["--data-file", f, "add", "item b"]) == 1
    assert main.main(["--data-file", f, "remove", "42"]) == 1
    assert "No item with id 42" in capsys.readouterr().err