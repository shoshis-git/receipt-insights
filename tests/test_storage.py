from datetime import date

import pytest

from receipts.models import Item, Receipt
from receipts.storage import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "data" / "receipts.db")


@pytest.fixture
def receipt():
    return make("r1")


def make(id, total=1420):
    items = [Item(name='חלב "טרי"', qty=0.5, total_agorot=None, category="מזון")]
    return Receipt(
        id=id, store="מכולת", date=date(2026, 12, 1), items=items, total_agorot=total
    )


def test_flagged_receipt_excluded_until_approved(store, receipt):
    store.save(receipt, ["total_mismatch"])
    assert store.approved() == []
    assert store.pending() == [(receipt, ["total_mismatch"])]
    assert store.all() == [receipt]
    store.approve(receipt.id)
    assert store.approved() == [receipt]
    assert store.pending() == []


def test_deleted_receipt_is_gone_and_others_stay(store, receipt):
    store.save(receipt, [])
    store.save(make("r2"), ["duplicate"])
    store.delete("r1")
    assert store.all() == [make("r2")]


def test_receipt_without_flags_is_approved(store, receipt):
    store.save(receipt, [])
    assert store.approved() == [receipt]
    assert store.pending() == []


def test_saving_again_updates_instead_of_adding(store):
    store.save(make("r1"), [])
    store.save(make("r2"), [])
    store.save(make("r1", total=999), [])
    assert store.approved() == [make("r1", total=999), make("r2")]


def test_saving_again_uses_the_new_flags(store, receipt):
    store.save(receipt, ["missing_field"])
    store.approve("r1")
    store.save(receipt, ["bad_date"])
    assert store.approved() == []
    assert store.pending() == [(receipt, ["bad_date"])]
    store.save(receipt, [])
    assert store.approved() == [receipt]


def test_receipts_are_kept_after_reopening(tmp_path, receipt):
    path = tmp_path / "receipts.db"
    Store(path).save(receipt, [])
    assert Store(path).approved() == [receipt]


def test_approving_an_unknown_receipt_is_an_error(store):
    with pytest.raises(KeyError, match="r9"):
        store.approve("r9")


def test_default_file_is_in_the_data_folder(tmp_path, monkeypatch, receipt):
    monkeypatch.chdir(tmp_path)
    Store().save(receipt, [])
    assert (tmp_path / "data" / "receipts.db").exists()
