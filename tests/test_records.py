from datetime import date

import pytest

import records
from records import Record, RecordEntry, Status
from storage import empty_data

DAY = date(2026, 12, 4)


def test_completed_forces_100_skipped_forces_0():
    assert RecordEntry(1, Status.COMPLETED, 10).progress == 100
    assert RecordEntry(1, Status.SKIPPED, 50).progress == 0


@pytest.mark.parametrize("p", [-1, 101, 2.5, "50", True])
def test_in_progress_rejects_bad_percentage(p):
    with pytest.raises(ValueError):
        RecordEntry(1, Status.IN_PROGRESS, p)


def test_in_progress_keeps_percentage():
    assert RecordEntry(1, Status.IN_PROGRESS, 40).progress == 40


def test_default_pending_and_overwrite():
    c = Record(DAY)
    assert c.get(7).status is Status.PENDING
    c.set_status(7, Status.IN_PROGRESS, 30)
    c.set_status(7, Status.COMPLETED)
    assert c.get(7).status is Status.COMPLETED and len(c.entries) == 1


def test_record_dict_round_trip():
    c = Record(DAY)
    c.set_status(1, Status.COMPLETED)
    c.set_status(2, Status.IN_PROGRESS, 60)
    assert Record.from_dict(c.to_dict()) == c


def test_store_and_retrieve_through_data_dict():
    data = empty_data()
    assert records.get_record(data, DAY).entries == {}
    c = Record(DAY)
    c.set_status(1, Status.SKIPPED)
    records.put_record(data, c)
    assert records.get_record(data, DAY) == c


def test_record_survives_json(tmp_path):
    import storage

    p = tmp_path / "d.json"
    data = empty_data()
    c = Record(DAY)
    c.set_status(1, Status.IN_PROGRESS, 25)
    records.put_record(data, c)
    storage.save(data, p)
    assert records.get_record(storage.load(p), DAY) == c