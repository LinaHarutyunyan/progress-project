import json

import pytest

import storage


def test_missing_file_gives_fresh_data(tmp_path):
    assert storage.load(tmp_path / "nope.json") == storage.empty_data()


def test_empty_file_gives_fresh_data(tmp_path):
    p = tmp_path / "d.json"
    p.write_text("")
    assert storage.load(p) == storage.empty_data()


def test_round_trip(tmp_path):
    p = tmp_path / "d.json"
    data = storage.empty_data()
    data["items"].append({"id": 1, "name": "Item A"})
    data["next_id"] = 2
    storage.save(data, p)
    assert storage.load(p) == data


def test_save_creates_parent_dirs_and_leaves_no_temp_files(tmp_path):
    p = tmp_path / "sub" / "d.json"
    storage.save(storage.empty_data(), p)
    assert [f.name for f in p.parent.iterdir()] == ["d.json"]


def test_missing_keys_are_filled_in(tmp_path):
    p = tmp_path / "d.json"
    p.write_text(json.dumps({"items": [{"id": 1, "name": "x"}]}))
    data = storage.load(p)
    assert data["records"] == {} and data["next_id"] == 1


@pytest.mark.parametrize("content", ["{not json", "[1, 2]"])
def test_invalid_file_raises(tmp_path, content):
    p = tmp_path / "d.json"
    p.write_text(content)
    with pytest.raises(storage.StorageError):
        storage.load(p)